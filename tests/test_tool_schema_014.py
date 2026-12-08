"""0.14.0 automation schema regression; provider transport is mocked, no API calls.

Reduced from tools/builtin.py AutomationCodeForm/AutomationFields at upstream
f8e9e6cef585b4bb83029d717ac4bef47ddb2a28. Optional[Any] produces the empty
anyOf branch that caused invalid_function_parameters in the reported request.
"""
import copy
import json
import unittest
from unittest.mock import AsyncMock, patch
from test_responses import m
import test_conversation_images as helpers
from test_conversation_images import Gemini


def spec():
    return {'name': 'manage_automation', 'description': 'Manage automations', 'parameters': {
        'type': 'object', 'properties': {
            'method': {'type': 'string', 'enum': ['create', 'update', 'delete']},
            'id': {'type': 'string'},
            'automation': {'type': 'object', 'properties': {
                'name': {'type': ['string', 'null']},
                'action': {'anyOf': [
                    {'type': 'object', 'properties': {'prompt': {'type': 'string'}}},
                    {'type': 'object', 'properties': {
                        'type': {'type': 'string', 'enum': ['code']},
                        'code': {'type': 'string'},
                        'args': {'anyOf': [{}, {'type': 'null'}], 'default': None}}},
                    {'type': 'null'}]},
                'folder_id': {'type': ['string', 'null']},
                'is_active': {'type': ['boolean', 'null']}}}}, 'required': ['method']}}


VALUE = {'action': {'type': 'code', 'code': 'result = args',
                    'args': {'nested': [1, False, None, {'한글': '유지'}]}}}


class SchemaTests(unittest.IsolatedAsyncioTestCase):
    def test_openai_schema_has_no_untyped_branch_and_keeps_registry(self):
        original = spec()
        snapshot = copy.deepcopy(original)
        for strict in (False, True):
            tool = m.ResponsesBody.transform_owui_tools(
                {'manage_automation': {'spec': original}}, strict=strict)[0]
            self.assertFalse(tool['strict'])
            self.assertEqual(tool['parameters']['properties']['automation']['type'], 'string')
            self.assertEqual(tool['parameters']['required'], ['method'])
            self.assertIn('Original schema:', tool['parameters']['properties']['automation']['description'])
            self.assertEqual(original, snapshot)

    async def test_openai_dispatch_preserves_nested_values_omission_and_explicit_null(self):
        for bridge_mode in (False, True):
            for value in (VALUE, {'folder_id': None}, {'is_active': False}):
                fn = AsyncMock(return_value='ok')
                tool = {'spec': spec(), 'callable': fn}
                if bridge_mode:
                    tool['_terminal_bridge'] = m._TerminalBridge(None, {})
                call = {'name': 'manage_automation', 'call_id': 'test',
                        'arguments': json.dumps({'method': 'update', 'automation': json.dumps(value)})}
                with patch.object(m, '_terminal_helper', return_value=None):
                    await m.Pipe._execute_function_calls([call], {'manage_automation': tool})
                fn.assert_awaited_once_with(method='update', automation=value)
                self.assertIsInstance(json.loads(call['arguments'])['automation'], str)

    async def test_malformed_json_never_executes(self):
        fn = AsyncMock()
        with self.assertRaisesRegex(ValueError, 'Invalid JSON-encoded'):
            await m.Pipe._execute_function_calls([{'name': 'manage_automation', 'call_id': 'bad',
                'arguments': json.dumps({'method': 'update', 'automation': '{bad'})}],
                {'manage_automation': {'spec': spec(), 'callable': fn}})
        fn.assert_not_awaited()
        wrapped = Gemini._named_native_tool('manage_automation', fn, set(), spec())
        self.assertFalse((await wrapped(method='update', automation='{bad'))['ok'])
        fn.assert_not_awaited()

    def test_typed_primitives_arrays_unchanged_and_free_maps_roundtrip(self):
        codec = m._ToolArgumentCodec
        schema = {'type': 'object', 'properties': {'paths': {'type': 'array', 'items': {'type': 'string'}},
            'mapping': {'type': 'object', 'additionalProperties': {'type': 'integer'}},
            'value': {'anyOf': [{}, {'type': 'null'}]}}}
        wire, encoded = codec.encode_schema(schema)
        self.assertEqual(encoded, {'mapping', 'value'})
        self.assertEqual(wire['properties']['paths'], schema['properties']['paths'])
        for value in ('literal string', 42, False, None, [1, {'key': True}]):
            self.assertEqual(codec.decode({'value': json.dumps(value)}, schema), {'value': value})
        self.assertEqual(codec.decode({}, schema), {})


class GeminiSchemaTests(unittest.IsolatedAsyncioTestCase):
    setUp = helpers.GeminiFullPipelineTests.setUp
    asyncTearDown = helpers.GeminiFullPipelineTests.asyncTearDown
    response = helpers.GeminiFullPipelineTests.response

    async def test_real_sdk_schema_and_afc_restore_complex_argument(self):
        from google.genai import types
        fn = AsyncMock(return_value={'ok': True})
        definition = spec()
        wrapped = Gemini._named_native_tool('manage_automation', fn, set(), definition)
        declaration = types.FunctionDeclaration.from_callable_with_api_option(callable=wrapped, api_option='GEMINI_API')
        self.assertEqual(declaration.parameters.properties['automation'].type.value, 'STRING')
        self.pipe.valves.ENABLE_CONVERSATION_IMAGES = False
        self.pipe.valves.AUTO_GOOGLE_SEARCH = False
        t = self.types
        call_response = t.GenerateContentResponse(candidates=[t.Candidate(content=t.Content(role='model', parts=[
            t.Part(function_call=t.FunctionCall(name='manage_automation', args={
                'method': 'update', 'automation': json.dumps(VALUE)}))]))])
        http = AsyncMock(side_effect=[call_response, self.response('Updated')])
        with patch.object(self.client.aio.models, '_generate_content', http), patch.dict(
                Gemini.pipe.__globals__, {'_terminal_helper': lambda *args: None}):
            await self.pipe.pipe({'model': 'gemini-4-hydrogen', 'stream': False,
                'messages': [{'role': 'user', 'content': 'Update this automation'}]},
                __tools__={'manage_automation': {'spec': definition, 'callable': fn, 'type': 'builtin'}})
        fn.assert_awaited_once_with(method='update', automation=VALUE)
        self.assertEqual(http.await_count, 2)
