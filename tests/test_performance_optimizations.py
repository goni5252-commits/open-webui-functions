"""Offline regression tests for Stages 1-3 performance optimizations and Mistral OCR removal."""
import asyncio
import base64
import inspect
import json
import logging
import sys
import types as pytypes
import unittest
from unittest.mock import AsyncMock, Mock, patch

import test_conversation_images as helpers
from test_gemini_latency import body as image_body
from test_responses import m, completed

Gemini = helpers.Gemini
PNG = helpers.PNG


class OpenAIPerformanceTests(unittest.IsolatedAsyncioTestCase):
    def test_mistral_ocr_completely_removed_and_legacy_valves_migrate(self):
        valves_cls = m.Pipe.Valves
        for removed in (
            "PDF_MISTRAL_PAGE_THRESHOLD",
            "PDF_MISTRAL_API_KEY",
            "PDF_MISTRAL_BASE_URL",
            "PDF_MISTRAL_MODEL",
        ):
            self.assertNotIn(removed, valves_cls.model_fields)
        self.assertFalse(hasattr(m.Pipe, "_mistral_pdf_text"))
        self.assertFalse(hasattr(m.Pipe, "_native_pdf_page_count"))
        # Saved OpenWebUI Valve dicts with retired Mistral keys must still load cleanly.
        migrated = valves_cls(
            PDF_MISTRAL_PAGE_THRESHOLD=50,
            PDF_MISTRAL_API_KEY="legacy-key",
            PDF_MISTRAL_BASE_URL="https://api.mistral.ai/v1",
            PDF_MISTRAL_MODEL="mistral-ocr-latest",
        )
        self.assertTrue(migrated.PDF_NATIVE_INPUT)

    def test_session_logger_debug_guard_and_tool_codec_defs_pruning(self):
        tok = m.SessionLogger.log_level.set(logging.INFO)
        try:
            self.assertFalse(m.SessionLogger.is_debug_enabled())
            m.SessionLogger.log_level.set(logging.DEBUG)
            self.assertTrue(m.SessionLogger.is_debug_enabled())
        finally:
            m.SessionLogger.log_level.reset(tok)

        schema = {
            "type": "object",
            "$defs": {
                "Alpha": {"type": "object", "properties": {"a": {"type": "string"}}},
                "Beta": {"type": "object", "properties": {"b": {"type": "integer"}}},
            },
            "properties": {
                "first": {"$ref": "#/$defs/Alpha"},
                "second": {"$ref": "#/$defs/Beta"},
            },
        }
        for codec in (m._ToolArgumentCodec, Gemini.pipe.__globals__["_ToolArgumentCodec"]):
            wire, encoded = codec.encode_schema(schema)
            self.assertEqual(encoded, {"first", "second"})
            self.assertIn("Alpha", wire["properties"]["first"]["description"])
            self.assertNotIn("Beta", wire["properties"]["first"]["description"])
            self.assertIn("Beta", wire["properties"]["second"]["description"])
            self.assertNotIn("Alpha", wire["properties"]["second"]["description"])

    async def test_session_logger_logs_cleaned_up_on_early_error(self):
        pipe = m.Pipe()
        pipe._pipe_impl = AsyncMock(side_effect=RuntimeError("boom"))
        sid = "early-error-session"
        m.SessionLogger.logs[sid].append("entry")
        await pipe.pipe(
            {"model": "gpt-6-sol", "messages": [{"role": "user", "content": "hi"}]},
            {"id": "u"},
            None,
            AsyncMock(),
            None,
            {"session_id": sid},
            {},
        )
        self.assertNotIn(sid, m.SessionLogger.logs)

    async def test_ordinary_text_skips_restore_history_and_image_tool(self):
        pipe = m.Pipe()
        pipe._run_streaming_loop = AsyncMock(return_value="ok")
        with patch.object(m._ConversationImages, "restore_history", AsyncMock()) as restore:
            await pipe._pipe_impl(
                {"model": "openai_responses.gpt-6-sol", "stream": True,
                 "messages": [{"role": "user", "content": "광합성의 명반응을 설명해줘"}]},
                {"id": "u"}, None, AsyncMock(), None,
                {"chat_id": "chat-1", "model": {"id": "openai_responses.gpt-6-sol"}}, {},
            )
        restore.assert_not_awaited()
        body = pipe._run_streaming_loop.call_args.args[0]
        self.assertNotIn("conversation_image", [t.get("name") for t in (body.tools or [])])

    async def test_streaming_deltas_coalesce_and_flush_final_text(self):
        pipe = m.Pipe()
        emitted = []

        async def emit(event):
            emitted.append(event)

        async def api(*args, **kwargs):
            for ch in ("안", "녕", "하", "세", "요", "!"):
                yield {"type": "response.output_text.delta", "delta": ch}
            yield {"type": "response.completed", "response": completed("안녕하세요!")}

        pipe.send_openai_responses_streaming_request = api
        result = await pipe._run_streaming_loop(
            m.ResponsesBody(model="gpt-6-sol", input="hi"),
            m.Pipe.Valves(PERSIST_TOOL_RESULTS=False, LOG_LEVEL="INFO"),
            emit,
            {},
            {},
        )
        self.assertEqual(result, "안녕하세요!")
        msg_events = [e["data"]["content"] for e in emitted if e["type"] == "chat:message"]
        # First delta emits immediately; rapid subsequent deltas coalesce; final flush emits full text.
        self.assertEqual(msg_events[0], "안")
        self.assertEqual(msg_events[-1], "안녕하세요!")
        self.assertLess(len(msg_events), 6)

    async def test_persist_items_batched_once_per_round(self):
        pipe = m.Pipe()
        calls = [
            {"type": "function_call", "id": "fc1", "call_id": "c1", "name": "echo", "arguments": '{"x": 1}'},
            {"type": "function_call", "id": "fc2", "call_id": "c2", "name": "echo", "arguments": '{"x": 2}'},
        ]
        turn = 0

        async def api(*args, **kwargs):
            nonlocal turn
            turn += 1
            if turn == 1:
                for item in calls:
                    yield {"type": "response.output_item.done", "item": item}
                yield {"type": "response.completed", "response": {"output": calls}}
            else:
                yield {"type": "response.completed", "response": completed("done")}

        pipe.send_openai_responses_streaming_request = api
        tools = {"echo": {"callable": AsyncMock(return_value="ok"), "spec": {"name": "echo", "parameters": {"type": "object", "properties": {"x": {"type": "integer"}}}}}}
        with patch.object(m, "persist_openai_response_items", AsyncMock(return_value="")) as persist:
            await pipe._run_streaming_loop(
                m.ResponsesBody(model="gpt-6-sol", input="run"),
                m.Pipe.Valves(PERSIST_TOOL_RESULTS=True),
                AsyncMock(),
                {"chat_id": "c", "message_id": "m", "model": {"id": "openai_responses.gpt-6-sol"}},
                tools,
            )
        # 2 function_calls + 2 function_call_outputs persisted in 1 batched DB call (not 3).
        persist.assert_awaited_once()
        self.assertEqual(len(persist.call_args.args[2]), 4)

    async def test_empty_delivery_recovery_short_circuits_without_second_llm_turn(self):
        pipe = m.Pipe()
        emitter = AsyncMock()
        display = AsyncMock()
        create = AsyncMock(return_value="checked system info")
        display_tool = {"type": "terminal", "tool_id": "machine:one", "callable": display}
        bridge = m._TerminalBridge(emitter, {"__metadata__": {"chat_id": "c"}})
        registry = {
            "display_file": display_tool,
            "run_command": {"type": "terminal", "tool_id": "machine:one", "callable": create},
        }
        tools = {n: {**t, "_terminal_bridge": bridge} for n, t in registry.items()}
        tools.update(bridge.delivery_tools(registry))
        responses = [
            {"status": "completed", "output": [{"type": "function_call", "id": "a", "call_id": "a", "name": "run_command", "arguments": '{"command":"uname"}'}]},
            completed("확인 결과입니다."),
            {"status": "completed", "output": [{"type": "function_call", "id": "b", "call_id": "b", "name": "deliver_terminal_files", "arguments": '{"paths":[]}'}]},
        ]
        seen = 0

        async def api(*args, **kwargs):
            nonlocal seen
            seen += 1
            yield {"type": "response.completed", "response": responses[seen - 1]}

        pipe.send_openai_responses_streaming_request = api
        with patch.object(m, "_terminal_helper", return_value=None):
            result = await pipe._run_streaming_loop(
                m.ResponsesBody(model="gpt-6-sol", input=[{"role": "user", "content": "check"}]),
                m.Pipe.Valves(PERSIST_TOOL_RESULTS=False),
                bridge.emit,
                {},
                tools,
            )
        self.assertEqual(seen, 3)  # No 4th redundant regeneration round!
        self.assertEqual(result, "확인 결과입니다.")
        display.assert_not_awaited()

    async def test_deliver_files_batches_parallel_paths_into_one_completion_event(self):
        emitter = AsyncMock()
        display = AsyncMock(side_effect=lambda path: {"path": path, "full_path": path, "exists": True})
        tool = {"type": "terminal", "tool_id": "machine:one", "callable": display}
        bridge = m._TerminalBridge(emitter, {"__metadata__": {"chat_id": "c"}})
        bridge.delivery_tools({"display_file": tool})
        with patch.object(m, "_terminal_helper", return_value=None):
            res = json.loads(await bridge.deliver_files(["/tmp/a.pdf", "/tmp/b.pdf", "/tmp/c.pdf"]))
        self.assertTrue(res["ok"])
        self.assertEqual(res["delivered"], ["/tmp/a.pdf", "/tmp/b.pdf", "/tmp/c.pdf"])
        completion_events = [c.args[0] for c in emitter.call_args_list if c.args[0].get("type") == "chat:completion"]
        self.assertEqual(len(completion_events), 1)

    async def test_auto_reasoning_router_compacts_inline_file_payloads(self):
        pipe = m.Pipe()
        pipe.send_openai_responses_nonstreaming_request = AsyncMock(
            return_value=completed('{"reasoning_effort":"low","explanation":"compact"}')
        )
        big_pdf = "data:application/pdf;base64," + ("A" * 50000)
        body = m.ResponsesBody(
            model="gpt-6.1-sol-auto",
            input=[{"role": "user", "content": [
                {"type": "input_text", "text": "요약해줘"},
                {"type": "input_file", "filename": "big.pdf", "file_data": big_pdf},
            ]}],
        )
        await pipe._route_auto_reasoning("gpt-6-luna", body, [], m.Pipe.Valves(), public_alias="gpt-6.1-sol-auto")
        router_sent = json.dumps(pipe.send_openai_responses_nonstreaming_request.call_args.args[0])
        self.assertNotIn("AAAA" * 100, router_sent)
        self.assertIn("big.pdf", router_sent)


class GeminiPerformanceAndStreamingToolTests(unittest.IsolatedAsyncioTestCase):
    setUp = helpers.GeminiFullPipelineTests.setUp
    asyncTearDown = helpers.GeminiFullPipelineTests.asyncTearDown
    response = helpers.GeminiFullPipelineTests.response
    tool_response = helpers.GeminiFullPipelineTests.tool_response

    def _stream_of(self, *items):
        async def gen():
            for item in items:
                if isinstance(item, BaseException):
                    raise item
                yield item
        return gen()

    async def test_ordinary_text_skips_restore_history_and_user_db_lookup(self):
        self.pipe.valves.ENABLE_CONVERSATION_IMAGES = True
        self.pipe.valves.ENABLE_FORWARD_USER_INFO_HEADERS = False
        self.pipe._get_client = lambda: self.client
        self.pipe._handle_streaming_response = lambda it, *a, **kw: it
        streaming = AsyncMock(return_value=object())
        users_mock = AsyncMock()
        with patch.object(self.client.aio.models, "generate_content_stream", streaming), \
             patch.object(helpers.GeminiImages, "restore_history", AsyncMock()) as restore, \
             patch.dict(Gemini.pipe.__globals__, {"Users": pytypes.SimpleNamespace(get_user_by_id=users_mock)}):
            await self.pipe.pipe(
                {"model": "gemini-4-hydrogen", "stream": True,
                 "messages": [{"role": "user", "content": "광합성의 원리를 알려줘"}]},
                __metadata__={"chat_id": "chat-1"},
                __user__={"id": "u1"},
            )
        restore.assert_not_awaited()
        users_mock.assert_not_awaited()

    async def test_visual_review_omits_deliver_terminal_files_and_streams(self):
        self.pipe.valves.NATIVE_TOOL_STREAMING_SAFE_MODE = True  # Even in safe mode, review must stream!
        self.pipe.valves.ENABLE_CONVERSATION_IMAGES = False
        self.pipe._get_client = lambda: self.client
        self.pipe._handle_streaming_response = lambda it, *a, **kw: it
        tools = {
            "run_command": {"type": "terminal", "tool_id": "terminal:1", "callable": AsyncMock(),
                            "spec": {"name": "run_command", "parameters": {"type": "object", "properties": {"command": {"type": "string"}}}}},
            "display_file": {"type": "terminal", "tool_id": "terminal:1", "callable": AsyncMock(),
                             "spec": {"name": "display_file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}},
        }
        streaming = AsyncMock(return_value=object())
        nonstream = AsyncMock(side_effect=AssertionError("Visual review must not force non-streaming"))
        with patch.object(self.client.aio.models, "generate_content_stream", streaming), \
             patch.object(self.client.aio.models, "generate_content", nonstream):
            await self.pipe.pipe(image_body("문제 오류 및 타당성 검토 부탁"), __tools__=tools)
        streaming.assert_awaited_once()
        cfg = streaming.call_args.kwargs["config"]
        self.assertFalse(any(callable(t) for t in (cfg.tools or [])))
        self.assertNotIn("deliver_terminal_files", str(cfg.system_instruction or ""))

    async def test_recover_file_delivery_short_circuits_on_empty_paths(self):
        ns = Gemini.pipe.__globals__
        bridge = ns["_TerminalBridge"](AsyncMock(), {})
        bridge.delivery_tools({"display_file": {"type": "terminal", "tool_id": "t:1", "callable": AsyncMock()}})
        bridge.terminal_work = True
        t = self.types
        empty_call = t.GenerateContentResponse(candidates=[t.Candidate(content=t.Content(role="model", parts=[
            t.Part(function_call=t.FunctionCall(name="deliver_terminal_files", args={"paths": []}))
        ]))])
        generate = AsyncMock(return_value=empty_call)
        orig = self.response("원래 완료된 답변입니다.")
        cfg = t.GenerateContentConfig()
        with patch.object(self.client.aio.models, "generate_content", generate):
            result = await self.pipe._recover_file_delivery(self.client, "gemini-4-hydrogen", [], cfg, orig, bridge)
        self.assertIs(result, orig)
        generate.assert_awaited_once()  # Only 1 check call, NO 2nd regeneration call!

    async def test_files_api_uri_cache_reused_across_turns(self):
        self.pipe.valves.GOOGLE_API_KEY = "test-key"
        self.pipe._get_client = lambda: self.client
        uploaded = pytypes.SimpleNamespace(state="ACTIVE", uri="https://files.google/abc", name="files/abc")
        upload_mock = AsyncMock(return_value=uploaded)
        with patch.object(self.client.aio.files, "upload", upload_mock):
            first = await self.pipe._upload_to_google_files_api(b"%PDF-big-data", "application/pdf", "a.pdf")
            second = await self.pipe._upload_to_google_files_api(b"%PDF-big-data", "application/pdf", "a.pdf")
        self.assertEqual(first, second)
        upload_mock.assert_awaited_once()

    def test_json_tool_result_rejects_nan_and_inf_and_background_skips_guidance(self):
        self.assertEqual(Gemini._json_tool_result({"ok": True, "n": 1.5}), {"ok": True, "n": 1.5})
        with self.assertRaises(ValueError):
            Gemini._json_tool_result({"bad": float("nan")})
        with self.assertRaises(ValueError):
            Gemini._json_tool_result({"bad": float("inf")})
        cfg = self.pipe._configure_generation({}, None, {"task": "title_generation"}, model_id="gemini-4-hydrogen")
        self.assertNotIn("응답 방식:", str(cfg.system_instruction or ""))
        self.assertEqual(cfg.http_options.retry_options.attempts, 1)

    def test_model_list_serves_stale_cache_on_transient_error(self):
        self.pipe._model_cache = [{"id": "gemini-4-hydrogen", "name": "Gemini 4 Hydrogen"}]
        self.pipe._model_cache_time = 0
        self.pipe._get_client = Mock(side_effect=RuntimeError("network down"))
        models = self.pipe.get_google_models()
        self.assertEqual(models[0]["id"], "gemini-4-hydrogen")

    async def test_stage3_streaming_tool_loop_streams_tokens_preserves_signature_and_runs_parallel(self):
        self.pipe.valves.NATIVE_TOOL_STREAMING_SAFE_MODE = False
        self.pipe.valves.ENABLE_CONVERSATION_IMAGES = False
        self.pipe.valves.AUTO_GOOGLE_SEARCH = False
        self.pipe._get_client = lambda: self.client
        t = self.types
        order = []

        async def slow_a(x: str):
            order.append("start_a")
            await asyncio.sleep(0.03)
            order.append("end_a")
            return {"a": x}

        async def slow_b(x: str):
            order.append("start_b")
            await asyncio.sleep(0.01)
            order.append("end_b")
            return {"b": x}

        tools = {
            "tool_a": {"type": "workspace", "callable": slow_a, "spec": {"name": "tool_a", "parameters": {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}}},
            "tool_b": {"type": "workspace", "callable": slow_b, "spec": {"name": "tool_b", "parameters": {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}}},
        }
        round1 = t.GenerateContentResponse(candidates=[t.Candidate(content=t.Content(role="model", parts=[
            t.Part(function_call=t.FunctionCall(name="tool_a", args={"x": "1"}, id="id-a"), thought_signature=b"sig-a"),
            t.Part(function_call=t.FunctionCall(name="tool_b", args={"x": "2"}, id="id-b"), thought_signature=b"sig-b"),
        ]))])
        stream_mock = AsyncMock(side_effect=[
            self._stream_of(round1),
            self._stream_of(self.response("첫째 "), self.response("청크")),
        ])
        with patch.object(self.client.aio.models, "generate_content_stream", stream_mock), \
             patch.dict(Gemini.pipe.__globals__, {"_terminal_helper": lambda *a: None}):
            gen = await self.pipe.pipe(
                {"model": "gemini-4-hydrogen", "stream": True,
                 "messages": [{"role": "user", "content": "병렬로 실행해줘"}]},
                __tools__=tools,
                __event_emitter__=AsyncMock(),
            )
            self.assertTrue(inspect.isasyncgen(gen))
            chunks = [chunk async for chunk in gen]

        self.assertEqual([c for c in chunks if isinstance(c, str)], ["첫째 ", "청크"])
        # Both tools started before the slower one finished => parallel execution verified.
        self.assertEqual(order[:2], ["start_a", "start_b"])
        # AFC disabled on stream calls and thought_signature preserved into round 2 contents.
        self.assertTrue(stream_mock.call_args_list[0].kwargs["config"].automatic_function_calling.disable)
        r2_contents = stream_mock.call_args_list[1].kwargs["contents"]
        self.assertEqual(r2_contents[1].parts[0].thought_signature, b"sig-a")
        self.assertEqual(r2_contents[1].parts[1].thought_signature, b"sig-b")

    async def test_stage3_streaming_tool_loop_emits_owui_014_card_and_short_circuits_empty_delivery(self):
        self.pipe.valves.NATIVE_TOOL_STREAMING_SAFE_MODE = False
        self.pipe.valves.ENABLE_CONVERSATION_IMAGES = False
        self.pipe.valves.AUTO_GOOGLE_SEARCH = False
        self.pipe._get_client = lambda: self.client
        t = self.types
        render = AsyncMock(return_value={"status": "accepted"})
        tools = {
            "render_visualization": {
                "type": "builtin",
                "tool_id": "builtin:render_visualization",
                "callable": render,
                "spec": {"name": "render_visualization", "parameters": {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}},
            }
        }
        call_resp = t.GenerateContentResponse(candidates=[t.Candidate(content=t.Content(role="model", parts=[
            t.Part(function_call=t.FunctionCall(name="render_visualization", args={"title": "차트"}), thought_signature=b"viz-sig")
        ]))])
        stream_mock = AsyncMock(side_effect=[
            self._stream_of(call_resp),
            self._stream_of(self.response("시각화 "), self.response("완료")),
        ])
        with patch.object(self.client.aio.models, "generate_content_stream", stream_mock), \
             patch.dict(Gemini.pipe.__globals__, {"_terminal_helper": lambda *a: None}):
            gen = await self.pipe.pipe(
                {"model": "gemini-4-hydrogen", "stream": True,
                 "messages": [{"role": "user", "content": "차트 그려줘"}]},
                __tools__=tools,
                __event_emitter__=AsyncMock(),
            )
            chunks = [chunk async for chunk in gen]

        self.assertEqual([c for c in chunks if isinstance(c, str)], ["시각화 ", "완료"])
        final_dict = next(c for c in chunks if isinstance(c, dict) and c.get("type") == "response.completed")
        output = final_dict["response"]["output"]
        self.assertEqual(output[0]["name"], "render_visualization")
        self.assertEqual(output[-1]["content"][0]["text"], "시각화 완료")

    async def test_stage3_streaming_image_tool_preserves_image_on_later_429(self):
        self.pipe.valves.NATIVE_TOOL_STREAMING_SAFE_MODE = False
        self.pipe.valves.AUTO_GOOGLE_SEARCH = False
        from google.genai.errors import ClientError
        err429 = ClientError(429, {"error": {"code": 429, "message": "Resource exhausted"}})
        stream_mock = AsyncMock(side_effect=[
            self._stream_of(self.tool_response()),
            self._stream_of(err429),
        ])
        with patch.object(self.client.aio.models, "generate_content_stream", stream_mock):
            gen = await self.pipe.pipe(
                {"model": "gemini-4-neon", "stream": True,
                 "messages": [{"role": "user", "content": "고양이를 그려줘"}]},
                __event_emitter__=AsyncMock(),
            )
            chunks = [c for c in [x async for x in gen] if isinstance(c, str)]
        combined = "".join(chunks)
        self.assertIn("![Generated Image", combined)
        self.assertIn("429", combined)
        self.image_api.assert_awaited_once()
        self.assertEqual(stream_mock.await_count, 2)


if __name__ == "__main__":
    unittest.main()
