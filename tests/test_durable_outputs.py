"""Offline durable output ACL, branch recovery and failure classification tests."""
import contextlib
import json
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch
from test_responses import m
from test_conversation_images import GeminiImages, Gemini, PNG, DATA


class DurableOutputTests(unittest.IsolatedAsyncioTestCase):
    def modules(self, result=None, owner='user', allowed=True):
        user = types.SimpleNamespace(id='user', role='user')
        self.chat = types.SimpleNamespace(user_id=owner, chat={'history': {'messages': {}}})
        self.chats = types.SimpleNamespace(
            get_chat_by_id=AsyncMock(return_value=self.chat), has_chat_access=AsyncMock(return_value=allowed),
            insert_chat_files=AsyncMock(return_value=[object()]),
            add_message_files_by_id_and_message_id=AsyncMock(side_effect=lambda cid, mid, files: files))
        self.upload = AsyncMock(return_value=result or {'id': 'saved-file'})
        @contextlib.asynccontextmanager
        async def db():
            yield object()
        self.user = user
        class Upload:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
        return {
            'fastapi': types.SimpleNamespace(UploadFile=Upload, BackgroundTasks=lambda: object()),
            'starlette.datastructures': types.SimpleNamespace(Headers=lambda values: values),
            'open_webui.models.users': types.SimpleNamespace(Users=types.SimpleNamespace(get_user_by_id=AsyncMock(return_value=user))),
            'open_webui.models.chats': types.SimpleNamespace(Chats=self.chats),
            'open_webui.routers.files': types.SimpleNamespace(upload_file=self.upload),
            'open_webui.internal.db': types.SimpleNamespace(get_async_db_context=db),
        }

    async def test_upload_dict_and_object_links_only_authorized_chat(self):
        for cls in (m._ConversationImages, GeminiImages):
            for value in ({'id':'saved-file'}, types.SimpleNamespace(id='saved-file')):
                modules = self.modules(value)
                with patch.dict(sys.modules, modules):
                    item = await cls.store_file(object(), {'id':'user'}, {'chat_id':'chat','message_id':'msg'}, PNG, 'image/png','image.png')
                self.assertEqual(item['url'], '/api/v1/files/saved-file/content')
                self.chats.insert_chat_files.assert_awaited_once_with('chat','msg',['saved-file'],'user')
                self.chats.add_message_files_by_id_and_message_id.assert_awaited_once()
                self.assertFalse(self.upload.call_args.kwargs['process'])

    async def test_cannot_attach_file_to_unauthorized_chat(self):
        modules = self.modules(owner='other', allowed=False)
        with patch.dict(sys.modules, modules):
            with self.assertRaisesRegex(ValueError, '쓰기 권한'):
                await m._ConversationImages.store_file(object(), {'id':'user'}, {'chat_id':'chat','message_id':'msg'}, PNG,'image/png','a.png')
        self.upload.assert_not_awaited()
        self.chats.has_chat_access.assert_awaited_once_with('chat', self.user, permission='write')

    async def test_link_failure_is_not_reported_as_shared_download(self):
        modules = self.modules()
        self.chats.insert_chat_files.return_value = None
        with patch.dict(sys.modules, modules):
            with self.assertRaisesRegex(ValueError, '공유 권한 연결'):
                await m._ConversationImages.store_file(object(), {'id':'user'}, {'chat_id':'chat','message_id':'msg'}, b'pdf','application/pdf','a.pdf')
        self.upload.assert_awaited_once()

    async def test_restore_only_selected_branch_even_if_current_id_is_sibling(self):
        for cls in (m._ConversationImages, GeminiImages):
            modules = self.modules()
            self.chat.chat = {'history': {'currentId':'sibling', 'messages': {
                'root': {'id':'root','role':'user','parentId':None,'content':'','files':[{'type':'image','id':'source'}]},
                'chosen': {'id':'chosen','role':'assistant','parentId':'root','content':'','files':[{'type':'image','id':'generated'}]},
                'sibling': {'id':'sibling','role':'assistant','parentId':'root','content':'','files':[{'type':'image','id':'private-sibling'}]}}}}
            session = cls([],[],{'id':'user'},object(),AsyncMock(),AsyncMock(),metadata={'chat_id':'chat','message_id':'new'})
            with patch.dict(sys.modules, modules):
                await session.restore_history([{'id':'chosen','role':'assistant','content':'truncated'}])
            urls = [e['url'] for e in session.entries.values()]
            self.assertEqual(len(urls), 2)
            self.assertTrue(any('/generated/' in u for u in urls))
            self.assertFalse(any('private-sibling' in u for u in urls))
            self.assertNotIn('/api/v1', session.policy())

    async def test_no_anchor_or_denied_chat_never_recovers_other_images(self):
        for denied in (False, True):
            modules = self.modules(owner='other', allowed=not denied)
            self.chat.chat = {'history': {'currentId':'old','messages':{'old':{'id':'old','role':'user','content':'','files':[{'type':'image','id':'secret'}]}}}}
            session = m._ConversationImages([],[],{'id':'user'},object(),AsyncMock(),AsyncMock(),metadata={'chat_id':'chat'})
            with patch.dict(sys.modules, modules):
                await session.restore_history([{'id':'old'}] if denied else [])
            self.assertEqual(session.entries, {})

    async def test_safety_error_keeps_id_and_is_not_retried(self):
        error = m._image_api_error(400, json.dumps({'error':{'message':'Your request was rejected by the safety system.'}}), {'x-request-id':'req_test'})
        api = AsyncMock(side_effect=error)
        session = m._ConversationImages([],[],{},None,AsyncMock(),api)
        first = await session.run('draw', 'create', '', [])
        second = await session.run('different prompt', 'create', '', [])
        self.assertEqual(first['code'], 'safety_rejected')
        self.assertEqual(first['stage'], 'image_api')
        self.assertEqual(first['request_id'], 'req_test')
        self.assertEqual(first,second)
        api.assert_awaited_once()

    async def test_missing_image_fails_before_paid_call(self):
        api = AsyncMock()
        session = m._ConversationImages([],[],{},None,AsyncMock(),api)
        result = await session.run('edit', 'edit', 'missing', [])
        self.assertEqual(result['code'], 'source_read_failed')
        api.assert_not_awaited()

    async def test_durable_terminal_card_uses_authorized_reader_and_stored_url(self):
        bridge = m._TerminalBridge(AsyncMock(), {'__request__':object(),'__user__':{'id':'user'},'__metadata__':{'chat_id':'chat','message_id':'msg','machine_id':'selected'}})
        tool = {'type':'machine','tool_id':'machine:selected','callable':AsyncMock(return_value={'exists':True,'path':'/out/a.pdf','displayed':False,'instance_user_id':'attacker'})}
        reader = AsyncMock(return_value=b'%PDF-test')
        saved = {'type':'file','id':'persisted','url':'/api/v1/files/persisted/content','name':'a.pdf'}
        store = AsyncMock(return_value=saved)
        with patch.object(m, '_terminal_helper', side_effect=lambda module,name: reader if name=='get_machine_file' else None), patch.object(m._ConversationImages,'store_file',store):
            result = await bridge.execute({'name':'display_file','call_id':'c','arguments':'{"path":"/out/a.pdf"}'},tool)
        self.assertTrue(json.loads(result)['download_verified'])
        parsed_card = json.loads(result)
        self.assertEqual(parsed_card['source'], 'open_webui')
        self.assertEqual(parsed_card['path'], '/api/v1/files/persisted/content')
        self.assertEqual(parsed_card['workspace_path'], '/out/a.pdf')
        self.assertEqual(bridge.output[1]['files'],[saved])
        self.assertNotIn('instance_user_id',reader.call_args.args[2])
        self.assertIn('c',bridge.displayed_calls)
        self.assertFalse(any(c.args[0]['type']=='machine:display_file' for c in bridge.emitter.call_args_list))
        # Re-displaying the same workspace path with a newly stored file ID replaces the single card.
        saved2 = {'type':'file','id':'persisted2','url':'/api/v1/files/persisted2/content','name':'a.pdf'}
        store.return_value = saved2
        with patch.object(m, '_terminal_helper', side_effect=lambda module,name: reader if name=='get_machine_file' else None), patch.object(m._ConversationImages,'store_file',store):
            result2 = await bridge.execute({'name':'display_file','call_id':'c2','arguments':'{"path":"/out/a.pdf"}'},tool)
        self.assertEqual(json.loads(result2)['path'], '/api/v1/files/persisted2/content')
        self.assertEqual(len(bridge.output), 2)
        self.assertEqual(bridge.output[1]['files'], [saved2])

    async def test_delivery_read_failure_cannot_be_success_card(self):
        bridge = m._TerminalBridge(AsyncMock(), {'__request__':object(),'__user__':{'id':'user'},'__metadata__':{'chat_id':'chat','machine_id':'one'}})
        tool = {'type':'machine','tool_id':'machine:one','callable':AsyncMock(return_value={'exists':True,'path':'/a.pdf'})}
        bridge.delivery_tools({'display_file':tool})
        reader = AsyncMock(side_effect=PermissionError('denied'))
        with patch.object(m, '_terminal_helper', side_effect=lambda module,name: reader if name=='get_machine_file' else None):
            result = json.loads(await bridge.deliver_files(['/a.pdf']))
        self.assertFalse(result['ok'])
        self.assertEqual(bridge.output,[])
        self.assertEqual(result['errors'][0]['tool_result']['code'],'file_delivery_failed')

    async def test_dedicated_model_reads_stored_image_without_unauthenticated_url_fetch(self):
        import base64
        pipe = m.Pipe()
        pipe.send_openai_images_request = AsyncMock(return_value={'data':[{'b64_json':base64.b64encode(PNG).decode()}]})
        session = m._ConversationImages([], [{'type':'image','id':'original'}], {}, None, AsyncMock(), AsyncMock())
        session.restore_history = AsyncMock()
        session._read = AsyncMock(return_value=(PNG,'image/png'))
        session._store = AsyncMock(return_value='/api/v1/files/output/content')
        result = await pipe._run_dedicated_image_model(
            m.ResponsesBody(model='gpt-image-2', input='배경을 파랗게 바꿔줘'), m.Pipe.Valves(), AsyncMock(), image_session=session)
        session._read.assert_awaited_once()
        self.assertEqual(pipe.send_openai_images_request.call_args.args[0]['image'], [PNG])
        self.assertIn('/api/v1/files/output/content', result)
        self.assertNotIn('base64',result)

    async def test_hwpx_display_file_generates_safe_html_preview_and_keeps_original_attachment(self):
        import io
        import zipfile
        buf = io.BytesIO()
        header_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head">'
            '<hh:refList>'
            '<hh:charProperties><hh:charPr id="1" height="1600" textColor="#1E3A8A"><hh:bold/></hh:charPr></hh:charProperties>'
            '<hh:paraProperties><hh:paraPr id="1"><hh:align horizontal="CENTER"/></hh:paraPr></hh:paraProperties>'
            '<hh:borderFills><hh:borderFill id="2"><hh:fillBrush><hh:winBrush faceColor="#E5E7EB"/></hh:fillBrush></hh:borderFill></hh:borderFills>'
            '</hh:refList></hh:head>'
        )
        section_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
            'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
            'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core">'
            '<hp:p paraPrIDRef="1"><hp:run charPrIDRef="1"><hp:t>가정통신문 &lt;script&gt;alert(1)&lt;/script&gt;</hp:t></hp:run></hp:p>'
            '<hp:p><hp:run><hp:pic><hc:img binaryItemIDRef="logo"/></hp:pic></hp:run></hp:p>'
            '<hp:p><hp:run><hp:tbl>'
            '<hp:tr><hp:tc borderFillIDRef="2"><hp:cellSpan colSpan="2" rowSpan="1"/><hp:subList><hp:p><hp:run><hp:t>구분</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tr>'
            '<hp:tr><hp:tc><hp:cellSpan colSpan="1" rowSpan="2"/><hp:subList><hp:p><hp:run><hp:t>출결</hp:t></hp:run></hp:p></hp:subList></hp:tc>'
            '<hp:tc><hp:subList><hp:p><hp:run><hp:t>증빙서류 안내</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tr>'
            '</hp:tbl></hp:run></hp:p>'
            '</hs:sec>'
        )
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('Contents/header.xml', header_xml)
            zf.writestr('Contents/section0.xml', section_xml)
            zf.writestr('BinData/logo.png', PNG)
        hwpx_bytes = buf.getvalue()

        bridge = m._TerminalBridge(AsyncMock(), {'__request__':object(),'__user__':{'id':'user'},'__metadata__':{'chat_id':'chat','message_id':'msg','machine_id':'selected'}})
        tool = {'type':'machine','tool_id':'machine:selected','callable':AsyncMock(return_value={'exists':True,'path':'/out/notice.hwpx'})}
        reader = AsyncMock(return_value=hwpx_bytes)
        captured_calls = []
        async def fake_store(request, user_info, metadata, data, mime, filename, *, attach_to_message=True, emitter=None):
            captured_calls.append((filename, mime, data, attach_to_message, emitter is not None))
            if mime == 'text/html':
                return {'type':'file','id':'preview-1','url':'/api/v1/files/preview-1/content','name':filename,'content_type':mime,'size':len(data)}
            return {'type':'file','id':'orig-hwpx','url':'/api/v1/files/orig-hwpx/content','name':filename,'content_type':mime,'size':len(data)}

        with patch.object(m, '_terminal_helper', side_effect=lambda module,name: reader if name=='get_machine_file' else None), patch.object(m._ConversationImages,'store_file',fake_store):
            result = await bridge.execute({'name':'display_file','call_id':'c-hwpx','arguments':'{"path":"/out/notice.hwpx"}'}, tool)

        parsed = json.loads(result)
        self.assertEqual(len(captured_calls), 2)
        self.assertEqual(captured_calls[0][0], 'notice.hwpx')
        self.assertTrue(captured_calls[0][3])  # Original HWPX attached to message chips
        self.assertTrue(captured_calls[0][4])  # Emitter passed so chat:message:files updates UI live
        self.assertEqual(captured_calls[1][1], 'text/html')
        self.assertFalse(captured_calls[1][3])  # HTML preview NOT duplicated in message chips
        self.assertFalse(captured_calls[1][4])
        html_text = captured_calls[1][2].decode('utf-8')
        self.assertNotIn('<script>', html_text)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html_text)
        self.assertIn('download="notice.hwpx"', html_text)
        self.assertIn('data:application/octet-stream;base64,', html_text)
        self.assertIn('text-align:center', html_text)
        self.assertIn('<strong>', html_text)
        self.assertIn('background-color:#E5E7EB', html_text)
        self.assertIn('colspan="2"', html_text)
        self.assertIn('rowspan="2"', html_text)
        self.assertIn('data:image/png;base64,', html_text)
        self.assertEqual(parsed['source'], 'open_webui')
        self.assertEqual(parsed['path'], '/api/v1/files/preview-1/content')
        self.assertTrue(parsed['name'].endswith('.html'))
        self.assertEqual(parsed['preview_type'], 'html')
        self.assertEqual(parsed['original_file']['id'], 'orig-hwpx')
        self.assertEqual(bridge.output[1]['files'][0]['id'], 'orig-hwpx')

        # Corrupt/non-ZIP HWPX falls back to original stored file without failing delivery.
        reader.return_value = b'not-a-zip'
        captured_calls.clear()
        with patch.object(m, '_terminal_helper', side_effect=lambda module,name: reader if name=='get_machine_file' else None), patch.object(m._ConversationImages,'store_file',fake_store):
            fallback = json.loads(await bridge.execute({'name':'display_file','call_id':'c-hwpx-2','arguments':'{"path":"/out/notice.hwpx"}'}, tool))
        self.assertEqual(len(captured_calls), 1)
        self.assertEqual(fallback['path'], '/api/v1/files/orig-hwpx/content')
        self.assertEqual(len(bridge.output), 2)  # Same workspace_path replaced the single card!

    async def test_store_file_preview_links_chat_access_without_message_attachment(self):
        modules = self.modules({'id': 'preview-file'})
        live_emitter = AsyncMock()
        with patch.dict(sys.modules, modules):
            item = await m._ConversationImages.store_file(
                object(), {'id': 'user'}, {'chat_id': 'chat', 'message_id': 'msg'},
                b'<html>preview</html>', 'text/html', 'doc.hwpx (미리보기).html',
                attach_to_message=False, emitter=live_emitter,
            )
        self.assertEqual(item['url'], '/api/v1/files/preview-file/content')
        self.chats.insert_chat_files.assert_awaited_once_with('chat', 'msg', ['preview-file'], 'user')
        self.chats.add_message_files_by_id_and_message_id.assert_not_awaited()
        live_emitter.assert_not_awaited()

        # Storing an attached file emits chat:message:files so the download chip renders live without refresh.
        modules = self.modules({'id': 'orig-file'})
        live_emitter.reset_mock()
        with patch.dict(sys.modules, modules):
            orig = await m._ConversationImages.store_file(
                object(), {'id': 'user'}, {'chat_id': 'chat', 'message_id': 'msg'},
                b'PK-hwpx', 'application/octet-stream', 'doc.hwpx',
                attach_to_message=True, emitter=live_emitter,
            )
        self.assertEqual(orig['url'], '/api/v1/files/orig-file/content')
        live_emitter.assert_awaited_once_with({'type': 'chat:message:files', 'data': {'files': [orig]}})

    async def test_display_file_image_and_terminal_read_file_do_not_duplicate_tool_images(self):
        bridge = m._TerminalBridge(
            AsyncMock(),
            {'__request__': object(), '__user__': {'id': 'user'},
             '__metadata__': {'chat_id': 'chat', 'message_id': 'msg', 'machine_id': 'selected'}},
        )
        # 1. Terminal read_file image inspection should never attach UI files into bridge.output.
        read_tool = {'type': 'machine', 'tool_id': 'machine:selected', 'callable': AsyncMock(return_value={'path': '/out/chart.png'})}
        async def fake_processor(req, name, processed, tool_type, **kwargs):
            return processed, [{'type': 'image', 'url': 'data:image/png;base64,abc', 'content_type': 'image/png'}], []
        with patch.object(m, '_terminal_helper', side_effect=lambda mod, name: fake_processor if name == 'process_tool_result' else None):
            await bridge.execute({'name': 'read_file', 'call_id': 'c-read', 'arguments': '{"path":"/out/chart.png"}'}, read_tool)
        self.assertEqual(bridge.output, [])

        # 2. Stored display_file PNG is attached to message.files, so function_call_output must omit duplicate `files`.
        display_tool = {'type': 'machine', 'tool_id': 'machine:selected', 'callable': AsyncMock(return_value={'exists': True, 'path': '/out/chart.png'})}
        reader = AsyncMock(return_value=PNG)
        saved_img = {'type': 'image', 'id': 'chart-id', 'url': '/api/v1/files/chart-id/content', 'name': 'chart.png', 'content_type': 'image/png'}
        store = AsyncMock(return_value=saved_img)
        def helper(mod, name):
            if name == 'get_machine_file':
                return reader
            if name == 'process_tool_result':
                return fake_processor
            return None
        with patch.object(m, '_terminal_helper', side_effect=helper), patch.object(m._ConversationImages, 'store_file', store):
            card = json.loads(await bridge.execute({'name': 'display_file', 'call_id': 'c-img', 'arguments': '{"path":"/out/chart.png"}'}, display_tool))
        self.assertEqual(card['source'], 'open_webui')
        self.assertEqual(card['path'], '/api/v1/files/chart-id/content')
        self.assertIn('c-img', bridge.displayed_calls)
        self.assertEqual(len(bridge.output), 2)
        self.assertNotIn('files', bridge.output[1])

    async def test_display_file_html_renders_full_height_embed_and_keeps_original_download(self):
        html_bytes = (
            '<!doctype html><html><head><meta charset="utf-8"><title>Chart</title></head>'
            '<body style="min-height:100vh"><div id="chart">ZTD</div></body></html>'
        ).encode('utf-8')
        bridge = m._TerminalBridge(
            AsyncMock(),
            {'__request__': object(), '__user__': {'id': 'user'},
             '__metadata__': {'chat_id': 'chat', 'message_id': 'msg', 'machine_id': 'selected'}},
        )
        tool = {'type': 'machine', 'tool_id': 'machine:selected', 'callable': AsyncMock(return_value={'exists': True, 'path': '/out/chart.html'})}
        reader = AsyncMock(return_value=html_bytes)
        saved_html = {'type': 'file', 'id': 'html-1', 'url': '/api/v1/files/html-1/content', 'name': 'chart.html', 'content_type': 'text/html'}
        store = AsyncMock(return_value=saved_html)
        with patch.object(m, '_terminal_helper', side_effect=lambda mod, name: reader if name == 'get_machine_file' else None), patch.object(m._ConversationImages, 'store_file', store):
            card = json.loads(await bridge.execute({'name': 'display_file', 'call_id': 'c-html', 'arguments': '{"path":"/out/chart.html"}'}, tool))

        self.assertEqual(card['type'], 'embed')
        self.assertEqual(card['source'], 'open_webui')
        self.assertTrue(card['download_verified'])
        self.assertEqual(card['path'], '/api/v1/files/html-1/content')
        self.assertEqual(card['workspace_path'], '/out/chart.html')
        self.assertIn('c-html', bridge.displayed_calls)
        self.assertEqual(len(bridge.output), 2)
        self.assertEqual(bridge.output[1]['files'], [saved_html])
        embeds = bridge.output[1].get('embeds')
        self.assertIsInstance(embeds, list)
        self.assertEqual(len(embeds), 1)
        self.assertIn('data-owui-autoheight', embeds[0])
        self.assertIn('data-owui-dlbar', embeds[0])
        self.assertIn('download="chart.html"', embeds[0])
        self.assertIn("type:'iframe:height'", embeds[0])
        self.assertIn('<div id="chart">ZTD</div>', embeds[0])

        # Re-displaying the same workspace path replaces the single embed entry cleanly.
        saved_html2 = {'type': 'file', 'id': 'html-2', 'url': '/api/v1/files/html-2/content', 'name': 'chart.html', 'content_type': 'text/html'}
        store.return_value = saved_html2
        with patch.object(m, '_terminal_helper', side_effect=lambda mod, name: reader if name == 'get_machine_file' else None), patch.object(m._ConversationImages, 'store_file', store):
            card2 = json.loads(await bridge.execute({'name': 'display_file', 'call_id': 'c-html-2', 'arguments': '{"path":"/out/chart.html"}'}, tool))
        self.assertEqual(card2['path'], '/api/v1/files/html-2/content')
        self.assertEqual(len(bridge.output), 2)
        self.assertEqual(len(bridge.output[1]['embeds']), 1)

        # Large interactive dashboards (e.g. 2.2 MB ztd-charts HTML) still embed via FullHeightIframe,
        # but intermediate streaming chunks defer large embeds until done=True / final_response().
        large_html = b'<!doctype html><html><body><div id="dash">' + b'x' * 2_200_000 + b'</div></body></html>'
        reader.return_value = large_html
        bridge.emitter.reset_mock()
        with patch.object(m, '_terminal_helper', side_effect=lambda mod, name: reader if name == 'get_machine_file' else None), patch.object(m._ConversationImages, 'store_file', store):
            large_card = json.loads(await bridge.execute({'name': 'display_file', 'call_id': 'c-html-large', 'arguments': '{"path":"/out/chart.html"}'}, tool))
        self.assertEqual(large_card['type'], 'embed')
        self.assertEqual(len(bridge.output[1]['embeds']), 1)
        # Intermediate emit from execute() (done=False) omits >200 KB embed from streaming payload.
        mid_event = bridge.emitter.call_args.args[0]
        self.assertNotIn('embeds', mid_event['data']['output'][1])
        # Completion emit (done=True) and final_response() include the full embed once.
        await bridge.emit({'type': 'chat:completion', 'data': {'content': '완료', 'done': True}})
        done_event = bridge.emitter.call_args.args[0]
        self.assertEqual(len(done_event['data']['output'][1]['embeds']), 1)
        final_resp = bridge.final_response('완료', {'stream': True})
        self.assertEqual(len(final_resp['response']['output'][1]['embeds']), 1)

        # Oversized (> 6 MB) or non-HTML payloads fall back to standard type="file" without embeds.
        self.assertIsNone(m._TerminalBridge._prepare_html_embed(b'\xff\xfe\x00not-utf8'))
        self.assertIsNone(m._TerminalBridge._prepare_html_embed(b'plain text without markup'))
        self.assertIsNone(m._TerminalBridge._prepare_html_embed(b'<div>' + b'a' * 6_000_005 + b'</div>'))
        reader.return_value = b'plain text without markup'
        with patch.object(m, '_terminal_helper', side_effect=lambda mod, name: reader if name == 'get_machine_file' else None), patch.object(m._ConversationImages, 'store_file', store):
            fallback = json.loads(await bridge.execute({'name': 'display_file', 'call_id': 'c-html-3', 'arguments': '{"path":"/out/chart.html"}'}, tool))
        self.assertEqual(fallback['type'], 'file')
        self.assertNotIn('embeds', bridge.output[1])


if __name__ == '__main__':
    unittest.main()
