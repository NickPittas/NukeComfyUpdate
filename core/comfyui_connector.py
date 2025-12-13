"""
ComfyUI API Connector

Handles HTTP communication with ComfyUI server including:
- Workflow management and execution
- Queue monitoring and progress tracking
- Image upload and download
- Server status checking
- WebSocket real-time updates
- Retry logic with exponential backoff
- Connection health monitoring
"""

# Prefer requests/websocket if available, but provide fallbacks
try:
    import requests  # type: ignore
except Exception:
    requests = None  # fallback session below

import json as json_mod
import time
import os
import uuid
import random
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
try:
    import websocket  # type: ignore
except Exception:
    websocket = None
import threading
from typing import Dict, List, Optional, Any, Callable
from urllib.parse import urljoin, urlencode
import nuke


class ExecutionState(Enum):
    """Execution state enum for tracking workflow progress."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ExecutionStatus:
    """Tracks the current execution status of a workflow."""
    prompt_id: str
    state: ExecutionState = ExecutionState.PENDING
    current_node: Optional[str] = None
    current_node_title: Optional[str] = None
    progress: float = 0.0
    progress_max: float = 100.0
    nodes_completed: int = 0
    nodes_total: int = 0
    cached_nodes: List[str] = field(default_factory=list)
    error_message: Optional[str] = None
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    outputs: Dict[str, Any] = field(default_factory=dict)

# Minimal urllib-based fallback when requests is unavailable
if requests is None:
    import urllib.request
    import urllib.error

    class _SimpleResponse:
        def __init__(self, status: int, content: bytes, headers: dict):
            self.status_code = status
            self._content = content
            self.headers = headers
        def json(self):
            try:
                return json_mod.loads(self._content.decode('utf-8'))
            except Exception:
                return {}
        @property
        def content(self) -> bytes:
            return self._content
        @property
        def text(self) -> str:
            try:
                return self._content.decode('utf-8', errors='ignore')
            except Exception:
                return ''

    class _SimpleSession:
        def get(self, url: str, params: dict | None = None, timeout: float | None = None):
            if params:
                sep = '&' if ('?' in url) else '?'
                url = f"{url}{sep}{urlencode(params)}"
            req = urllib.request.Request(url, method='GET')
            try:
                with urllib.request.urlopen(req, timeout=timeout or 5) as resp:
                    data = resp.read()
                    return _SimpleResponse(getattr(resp, 'status', 200), data, dict(resp.headers))
            except urllib.error.HTTPError as he:
                body = he.read() if hasattr(he, 'read') else b''
                return _SimpleResponse(he.code, body, dict(he.headers) if hasattr(he, 'headers') else {})
            except Exception as e:
                msg = f"{e.__class__.__name__}: {e}".encode('utf-8', errors='ignore')
                return _SimpleResponse(0, msg, {})
        def post(self, url: str, json: dict | None = None, files=None, timeout: float | None = None):
            data = b''
            headers = {'Accept': 'application/json'}
            if files is not None:
                # Build multipart/form-data body
                boundary = '----NukeComfyBoundary7d8b9c0a'
                headers['Content-Type'] = f'multipart/form-data; boundary={boundary}'
                parts: list[bytes] = []
                def _add_field(name: str, value: str):
                    parts.append(f"--{boundary}\r\n".encode('utf-8'))
                    parts.append(f"Content-Disposition: form-data; name=\"{name}\"\r\n\r\n".encode('utf-8'))
                    parts.append(str(value).encode('utf-8'))
                    parts.append(b"\r\n")
                def _add_file(name: str, filename: str, content: bytes, content_type: str):
                    parts.append(f"--{boundary}\r\n".encode('utf-8'))
                    cd = f"Content-Disposition: form-data; name=\"{name}\"; filename=\"{filename}\"\r\n"
                    parts.append(cd.encode('utf-8'))
                    parts.append(f"Content-Type: {content_type}\r\n\r\n".encode('utf-8'))
                    parts.append(content)
                    parts.append(b"\r\n")
                for key, val in (files or {}).items():
                    try:
                        if isinstance(val, tuple):
                            if len(val) == 3:
                                fname, fobj, ctype = val
                                if hasattr(fobj, 'read'):
                                    content = fobj.read()
                                elif isinstance(fobj, (bytes, bytearray)):
                                    content = bytes(fobj)
                                else:
                                    content = str(fobj).encode('utf-8')
                                _add_file(key, fname or 'upload.bin', content, ctype or 'application/octet-stream')
                            elif len(val) == 2 and val[0] is None:
                                _add_field(key, val[1])
                            else:
                                _add_field(key, str(val))
                        else:
                            _add_field(key, str(val))
                    except Exception:
                        _add_field(key, '')
                parts.append(f"--{boundary}--\r\n".encode('utf-8'))
                data = b''.join(parts)
            elif json is not None:
                data = json_mod.dumps(json).encode('utf-8')
                headers['Content-Type'] = 'application/json'
            req = urllib.request.Request(url, data=data, headers=headers, method='POST')
            try:
                with urllib.request.urlopen(req, timeout=timeout or 5) as resp:
                    body = resp.read()
                    return _SimpleResponse(getattr(resp, 'status', 200), body, dict(resp.headers))
            except urllib.error.HTTPError as he:
                body = he.read() if hasattr(he, 'read') else b''
                return _SimpleResponse(he.code, body, dict(he.headers) if hasattr(he, 'headers') else {})
            except Exception as e:
                msg = f"{e.__class__.__name__}: {e}".encode('utf-8', errors='ignore')
                return _SimpleResponse(0, msg, {})
        def close(self):
            pass


    # Bind fallback as requests-like API
    class requests:  # type: ignore
        Session = _SimpleSession


class ComfyUIConnector:
    """Main connector class for ComfyUI API communication"""

    # Default retry settings
    DEFAULT_MAX_RETRIES = 3
    DEFAULT_RETRY_DELAY = 1.0  # seconds
    DEFAULT_RETRY_BACKOFF = 2.0  # exponential backoff multiplier

    def __init__(self, server_url: str = "http://127.0.0.1:8188", timeout: int = 30,
                 max_retries: int = 3):
        """
        Initialize ComfyUI connector

        Args:
            server_url: ComfyUI server URL
            timeout: Request timeout in seconds
            max_retries: Maximum retry attempts for failed requests
        """
        self.server_url = server_url.rstrip('/')
        self.timeout = timeout
        self.max_retries = max_retries
        self.client_id = str(uuid.uuid4())
        self.ws = None
        self.progress_callback = None
        self.status_callback = None
        self.executing_callback = None
        self.executed_callback = None
        self.error_callback = None
        self.session = requests.Session()

        # Execution tracking
        self.current_execution: Optional[ExecutionStatus] = None
        self._execution_lock = threading.Lock()

        # Health monitoring
        self._health_monitor_thread: Optional[threading.Thread] = None
        self._monitoring = False
        self._connection_lost_callback: Optional[Callable] = None

    def _request_with_retry(self, method: str, url: str, max_retries: int = None,
                           **kwargs) -> Optional[Any]:
        """
        Execute HTTP request with exponential backoff retry.

        Args:
            method: HTTP method ('get' or 'post')
            url: Request URL
            max_retries: Override default max retries
            **kwargs: Additional arguments passed to session.get/post

        Returns:
            Response object or None if all retries failed
        """
        retries = max_retries if max_retries is not None else self.max_retries
        last_error = None

        for attempt in range(retries):
            try:
                if method.lower() == 'get':
                    response = self.session.get(url, **kwargs)
                elif method.lower() == 'post':
                    response = self.session.post(url, **kwargs)
                else:
                    raise ValueError(f"Unsupported HTTP method: {method}")

                # Don't retry client errors (4xx), only server errors (5xx) or connection issues
                if response.status_code < 500:
                    return response

                # Server error - will retry
                last_error = f"HTTP {response.status_code}"

            except Exception as e:
                last_error = str(e)

            # Calculate wait time with exponential backoff and jitter
            if attempt < retries - 1:
                wait_time = (self.DEFAULT_RETRY_DELAY * (self.DEFAULT_RETRY_BACKOFF ** attempt)
                            + random.uniform(0, 1))
                print(f"[ComfyUI] Request failed ({last_error}), retrying in {wait_time:.1f}s "
                      f"(attempt {attempt + 1}/{retries})")
                time.sleep(wait_time)

        print(f"[ComfyUI] Request failed after {retries} attempts: {last_error}")
        return None

    def test_connection(self) -> bool:
        """Test connection to ComfyUI server"""
        try:
            response = self.session.get(f"{self.server_url}/system_stats", timeout=5)
            return response.status_code == 200
        except Exception as e:
            print(f"Connection test failed: {e}")
            return False

    def get_system_stats(self) -> Optional[Dict]:
        """Get ComfyUI system statistics"""
        try:
            response = self.session.get(f"{self.server_url}/system_stats", timeout=self.timeout)
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            print(f"Failed to get system stats: {e}")
        return None

    def get_queue_status(self) -> Optional[Dict]:
        """Get current queue status"""
        try:
            response = self.session.get(f"{self.server_url}/queue", timeout=self.timeout)
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            print(f"Failed to get queue status: {e}")
        return None

    def get_history(self, prompt_id: str = None) -> Optional[Dict]:
        """Get execution history"""
        try:
            url = f"{self.server_url}/history"
            if prompt_id:
                url += f"/{prompt_id}"
            response = self.session.get(url, timeout=self.timeout)
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            print(f"Failed to get history: {e}")
        return None

    def upload_image(self, image_path: str, subfolder: str = "", overwrite: bool = False) -> Optional[Dict]:
        """Upload image to ComfyUI server with retry logic."""
        last_error = None
        for attempt in range(self.max_retries):
            try:
                with open(image_path, 'rb') as f:
                    files = {
                        'image': (os.path.basename(image_path), f, 'image/png'),
                        'subfolder': (None, subfolder),
                        'overwrite': (None, str(overwrite).lower())
                    }
                    response = self.session.post(f"{self.server_url}/upload/image",
                                               files=files, timeout=self.timeout)
                    if response.status_code == 200:
                        return response.json()
                    if response.status_code < 500:
                        # Client error - don't retry
                        print(f"[ComfyUI] Upload failed: HTTP {response.status_code}")
                        return None
                    last_error = f"HTTP {response.status_code}"
            except Exception as e:
                last_error = str(e)

            if attempt < self.max_retries - 1:
                wait_time = self.DEFAULT_RETRY_DELAY * (self.DEFAULT_RETRY_BACKOFF ** attempt)
                print(f"[ComfyUI] Upload failed ({last_error}), retrying in {wait_time:.1f}s")
                time.sleep(wait_time)

        print(f"[ComfyUI] Failed to upload image after {self.max_retries} attempts: {last_error}")
        return None

    def download_image(self, filename: str, subfolder: str = "", folder_type: str = "output") -> Optional[bytes]:
        """Download image from ComfyUI server with retry logic."""
        params = {
            'filename': filename,
            'subfolder': subfolder,
            'type': folder_type
        }
        # ComfyUI typically serves files at /view; some deployments/plugins expose /api/view.
        for path in ("/view", "/api/view"):
            response = self._request_with_retry('get', f"{self.server_url}{path}",
                                               params=params, timeout=self.timeout)
            if response and response.status_code == 200:
                return response.content
        return None

        def download_by_url(self, url_path_or_full: str) -> Optional[bytes]:
            """Download bytes from a ComfyUI-provided URL (often from history output entries).

            Supports absolute URLs or server-relative paths like '/view?...' or '/api/view?...'.
            """
            try:
                if not url_path_or_full:
                    return None

                if url_path_or_full.startswith("http://") or url_path_or_full.startswith("https://"):
                    url = url_path_or_full
                else:
                    if not url_path_or_full.startswith("/"):
                        url_path_or_full = "/" + url_path_or_full
                    url = f"{self.server_url}{url_path_or_full}"

                response = self._request_with_retry('get', url, timeout=self.timeout)
                if response and getattr(response, 'status_code', None) == 200:
                    return response.content
                status = getattr(response, 'status_code', None)
                self.logger.error(f"Failed to download by url {url}: HTTP {status}")
                return None
            except Exception as e:
                self.logger.error(f"Failed to download by url {url_path_or_full}: {e}")
                return None

    def queue_prompt(self, workflow: Dict, progress_callback: Callable = None) -> Optional[str]:
        """
        Queue a workflow for execution

        Args:
            workflow: ComfyUI workflow dictionary
            progress_callback: Optional callback for progress updates

        Returns:
            Prompt ID if successful, None otherwise
        """
        try:
            self.progress_callback = progress_callback

            prompt_data = {
                "prompt": workflow,
                "client_id": self.client_id
            }

            response = self.session.post(f"{self.server_url}/prompt",
                                       json=prompt_data, timeout=self.timeout)

            if response.status_code == 200:
                result = response.json()
                prompt_id = result.get('prompt_id')

                if prompt_id and progress_callback:
                    # Start WebSocket connection for progress monitoring
                    self._start_progress_monitoring(prompt_id)

                return prompt_id
            # Retry-once path for validation errors: auto-remap values using error payload
            if response.status_code == 400:
                try:
                    data = response.json()
                except Exception:
                    data = None
                if isinstance(data, dict) and data.get('error', {}).get('type') == 'prompt_outputs_failed_validation':
                    node_errors = data.get('node_errors') or {}
                    # Extract options from input_config and remap values in-place
                    def _extract_options(input_config):
                        # input_config may be [[options...], {meta...}] or a flat list
                        if isinstance(input_config, list):
                            if len(input_config) > 0 and isinstance(input_config[0], list):
                                cand = input_config[0]
                                if all(isinstance(x, str) for x in cand):
                                    return cand
                            if all(isinstance(x, str) for x in input_config):
                                return input_config
                        return []
                    def _best_match(value: str, options: list) -> str:
                        norm_value = (value or '').strip()
                        base = norm_value.replace('\\', '/').split('/')[-1]
                        if options:
                            if norm_value in options:
                                return norm_value
                            if base in options:
                                return base
                            low_map = {o.lower(): o for o in options}
                            if norm_value.lower() in low_map:
                                return low_map[norm_value.lower()]
                            if base.lower() in low_map:
                                return low_map[base.lower()]
                            for o in options:
                                if isinstance(o, str) and o.endswith(base):
                                    return o
                        # Heuristic folders
                        lb = base.lower()
                        if lb.startswith('wan2.1') or lb.startswith('wan21'):
                            return f"Wan 2.1\\{base}"
                        if lb.startswith('wan2.2') or lb.startswith('wan22') or 'wan2.2' in lb:
                            return f"Wan 2.2\\{base}"
                        if lb.startswith('qwen'):
                            return f"Qwen\\{base}"
                        if lb.startswith('flux'):
                            return f"Flux\\{base}"
                        if lb.startswith('nsfw'):
                            return f"NSFW\\{base}"
                        return norm_value
                    changed = False
                    for nid, info in (node_errors or {}).items():
                        try:
                            cls = (info or {}).get('class_type')
                            errs = (info or {}).get('errors') or []
                            for e in errs:
                                details = e.get('details') or ''
                                # details format like: "unet_name: 'value' not in ..."
                                if isinstance(details, str) and ':' in details:
                                    param_name = details.split(':', 1)[0].strip()
                                else:
                                    param_name = (e.get('extra_info') or {}).get('input_name')
                                received = (e.get('extra_info') or {}).get('received_value')
                                input_conf = (e.get('extra_info') or {}).get('input_config')
                                options = _extract_options(input_conf)
                                mapped = _best_match(received, options)
                                # Update prompt in-place
                                nkey = str(nid)
                                if nkey in workflow and 'inputs' in workflow[nkey] and param_name:
                                    if workflow[nkey]['inputs'].get(param_name) != mapped:
                                        print(f"[ComfyUI] Auto-remapped {cls}.{param_name}: '{received}' -> '{mapped}' (retry)")
                                        workflow[nkey]['inputs'][param_name] = mapped
                                        changed = True
                        except Exception:
                            continue
                    if changed:
                        # Retry once with the updated workflow
                        prompt_data = {
                            "prompt": workflow,
                            "client_id": self.client_id
                        }
                        response2 = self.session.post(f"{self.server_url}/prompt",
                                                       json=prompt_data, timeout=self.timeout)
                        if response2.status_code == 200:
                            result = response2.json()
                            prompt_id = result.get('prompt_id')
                            if prompt_id and progress_callback:
                                self._start_progress_monitoring(prompt_id)
                            return prompt_id
                        else:
                            try:
                                err_body2 = getattr(response2, 'text', None)
                                if not err_body2:
                                    err_body2 = response2.content.decode('utf-8', errors='ignore')
                            except Exception:
                                err_body2 = '<no body>'
                            print(f"Failed to queue prompt (retry): HTTP {response2.status_code}: {err_body2}")
                            return None
            # Non-200 fallback logging
            try:
                err_body = getattr(response, 'text', None)
                if not err_body:
                    err_body = response.content.decode('utf-8', errors='ignore')
            except Exception:
                err_body = '<no body>'
            print(f"Failed to queue prompt: HTTP {response.status_code}: {err_body}")
            return None
        except Exception as e:
            print(f"Failed to queue prompt: {e}")
        return None

    def wait_for_completion(self, prompt_id: str, check_interval: float = 1.0) -> Optional[Dict]:
        """
        Wait for workflow execution to complete

        Args:
            prompt_id: The prompt ID to wait for
            check_interval: How often to check status (seconds)

        Returns:
            Execution result or None if failed
        """
        while True:
            try:
                history = self.get_history(prompt_id)
                if history and prompt_id in history:
                    return history[prompt_id]

                # Check if still in queue
                queue = self.get_queue_status()
                if queue:
                    # Check running queue
                    running = queue.get('queue_running', [])
                    pending = queue.get('queue_pending', [])

                    found_in_queue = any(item[1] == prompt_id for item in running + pending)
                    if not found_in_queue:
                        # Not in queue and not in history - might have failed
                        print(f"Prompt {prompt_id} not found in queue or history")
                        return None

                time.sleep(check_interval)

            except Exception as e:
                print(f"Error waiting for completion: {e}")
                return None

    def _start_progress_monitoring(self, prompt_id: str):
        """Start WebSocket connection for progress monitoring with full message handling."""
        if websocket is None:
            return

        # Initialize execution status
        with self._execution_lock:
            self.current_execution = ExecutionStatus(
                prompt_id=prompt_id,
                state=ExecutionState.PENDING,
                start_time=datetime.now()
            )

        def monitor_progress():
            try:
                ws_url = self.server_url.replace('http://', 'ws://').replace('https://', 'wss://')
                ws_url += f"/ws?clientId={self.client_id}"

                # Throttle noisy decode/parse errors (some servers/plugins may send binary frames)
                last_parse_error_ts = 0.0
                parse_error_count = 0

                def on_message(ws, message):
                    try:
                        nonlocal last_parse_error_ts, parse_error_count

                        # websocket-client can deliver either text (str) or binary (bytes).
                        # ComfyUI progress messages are JSON; ignore binary frames.
                        if isinstance(message, (bytes, bytearray)):
                            # Fast path: ignore obvious binary frames
                            if len(message) == 0:
                                return
                            try:
                                msg_text = message.decode('utf-8')
                            except Exception:
                                # Not JSON/text; ignore
                                return
                        elif isinstance(message, str):
                            msg_text = message
                        else:
                            # Unknown payload type
                            return

                        s = msg_text.lstrip()
                        if not s or s[0] not in ('{', '['):
                            # Not JSON
                            return

                        data = json_mod.loads(msg_text)
                        msg_type = data.get('type')
                        msg_data = data.get('data', {})

                        with self._execution_lock:
                            if self.current_execution is None:
                                return

                            # Handle different message types
                            if msg_type == 'status':
                                # Queue status update
                                queue_remaining = msg_data.get('status', {}).get('exec_info', {}).get('queue_remaining', 0)
                                if self.status_callback:
                                    self.status_callback({
                                        'type': 'status',
                                        'queue_remaining': queue_remaining,
                                        'prompt_id': prompt_id
                                    })

                            elif msg_type == 'execution_start':
                                # Workflow execution started
                                self.current_execution.state = ExecutionState.RUNNING
                                self.current_execution.start_time = datetime.now()
                                if self.progress_callback:
                                    self.progress_callback({
                                        'type': 'execution_start',
                                        'prompt_id': msg_data.get('prompt_id', prompt_id)
                                    })

                            elif msg_type == 'executing':
                                # Node execution update
                                node_id = msg_data.get('node')
                                if node_id is None:
                                    # Execution complete
                                    self.current_execution.state = ExecutionState.COMPLETED
                                    self.current_execution.end_time = datetime.now()
                                    self.current_execution.progress = 100.0
                                else:
                                    self.current_execution.current_node = node_id
                                    self.current_execution.state = ExecutionState.RUNNING

                                if self.executing_callback:
                                    self.executing_callback({
                                        'type': 'executing',
                                        'node': node_id,
                                        'prompt_id': msg_data.get('prompt_id', prompt_id)
                                    })

                            elif msg_type == 'executed':
                                # Node completed with outputs
                                node_id = msg_data.get('node')
                                output = msg_data.get('output', {})
                                self.current_execution.nodes_completed += 1
                                if node_id:
                                    self.current_execution.outputs[node_id] = output

                                if self.executed_callback:
                                    self.executed_callback({
                                        'type': 'executed',
                                        'node': node_id,
                                        'output': output,
                                        'prompt_id': msg_data.get('prompt_id', prompt_id)
                                    })

                            elif msg_type == 'execution_cached':
                                # Nodes using cached results
                                cached_nodes = msg_data.get('nodes', [])
                                self.current_execution.cached_nodes.extend(cached_nodes)
                                if self.progress_callback:
                                    self.progress_callback({
                                        'type': 'execution_cached',
                                        'nodes': cached_nodes,
                                        'prompt_id': msg_data.get('prompt_id', prompt_id)
                                    })

                            elif msg_type == 'execution_error':
                                # Error during execution
                                self.current_execution.state = ExecutionState.FAILED
                                self.current_execution.end_time = datetime.now()
                                error_msg = msg_data.get('exception_message', 'Unknown error')
                                self.current_execution.error_message = error_msg

                                if self.error_callback:
                                    self.error_callback({
                                        'type': 'execution_error',
                                        'message': error_msg,
                                        'node_id': msg_data.get('node_id'),
                                        'node_type': msg_data.get('node_type'),
                                        'prompt_id': msg_data.get('prompt_id', prompt_id)
                                    })

                            elif msg_type == 'progress':
                                # Step progress within a node
                                value = msg_data.get('value', 0)
                                max_value = msg_data.get('max', 100)
                                self.current_execution.progress = (value / max_value) * 100 if max_value > 0 else 0
                                self.current_execution.progress_max = max_value

                                if self.progress_callback:
                                    self.progress_callback({
                                        'type': 'progress',
                                        'value': value,
                                        'max': max_value,
                                        'node': msg_data.get('node'),
                                        'prompt_id': msg_data.get('prompt_id', prompt_id)
                                    })

                    except Exception as e:
                        # Avoid spamming the Script Editor on repeated parse errors
                        now = time.time()
                        parse_error_count += 1
                        if (now - last_parse_error_ts) > 5.0 or parse_error_count <= 3:
                            last_parse_error_ts = now
                            print(f"[ComfyUI] Error processing WebSocket message: {e}")

                def on_error(ws, error):
                    print(f"[ComfyUI] WebSocket error: {error}")
                    with self._execution_lock:
                        if self.current_execution:
                            self.current_execution.state = ExecutionState.FAILED
                            self.current_execution.error_message = str(error)

                def on_close(ws, close_status_code, close_msg):
                    pass  # Silent close - normal behavior

                def on_open(ws):
                    pass  # Connection established

                self.ws = websocket.WebSocketApp(ws_url,
                                               on_message=on_message,
                                               on_error=on_error,
                                               on_close=on_close,
                                               on_open=on_open)
                self.ws.run_forever()

            except Exception as e:
                print(f"[ComfyUI] Failed to start progress monitoring: {e}")

        # Start monitoring in separate thread
        thread = threading.Thread(target=monitor_progress, daemon=True)
        thread.start()

    def interrupt_execution(self) -> bool:
        """Interrupt current execution"""
        try:
            response = self.session.post(f"{self.server_url}/interrupt", timeout=self.timeout)
            return response.status_code == 200
        except Exception as e:
            print(f"Failed to interrupt execution: {e}")
            return False

    def clear_queue(self) -> bool:
        """Clear the execution queue"""
        try:
            data = {"clear": True}
            response = self.session.post(f"{self.server_url}/queue",
                                       json=data, timeout=self.timeout)
            return response.status_code == 200
        except Exception as e:
            print(f"Failed to clear queue: {e}")
            return False

    def get_object_info(self) -> Optional[Dict]:
        """Get information about available ComfyUI nodes"""
        try:
            response = self.session.get(f"{self.server_url}/object_info", timeout=self.timeout)
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            print(f"Failed to get object info: {e}")
        return None

    def close(self):
        """Close connections and cleanup"""
        self.stop_health_monitor()
        if self.ws:
            self.ws.close()
        self.session.close()

    # Callback setters for WebSocket events
    def set_progress_callback(self, callback: Callable):
        """Set callback for progress updates."""
        self.progress_callback = callback

    def set_status_callback(self, callback: Callable):
        """Set callback for queue status updates."""
        self.status_callback = callback

    def set_executing_callback(self, callback: Callable):
        """Set callback for node execution start."""
        self.executing_callback = callback

    def set_executed_callback(self, callback: Callable):
        """Set callback for node completion."""
        self.executed_callback = callback

    def set_error_callback(self, callback: Callable):
        """Set callback for execution errors."""
        self.error_callback = callback

    def get_execution_status(self) -> Optional[ExecutionStatus]:
        """Get current execution status."""
        with self._execution_lock:
            return self.current_execution

    # Health monitoring
    def start_health_monitor(self, interval: int = 30, on_connection_lost: Callable = None):
        """
        Start background thread to monitor connection health.

        Args:
            interval: How often to check connection (seconds)
            on_connection_lost: Callback when connection is lost
        """
        if self._monitoring:
            return

        self._monitoring = True
        self._connection_lost_callback = on_connection_lost

        def monitor():
            consecutive_failures = 0
            while self._monitoring:
                if self.test_connection():
                    consecutive_failures = 0
                else:
                    consecutive_failures += 1
                    if consecutive_failures >= 2 and self._connection_lost_callback:
                        self._connection_lost_callback()
                time.sleep(interval)

        self._health_monitor_thread = threading.Thread(target=monitor, daemon=True)
        self._health_monitor_thread.start()

    def stop_health_monitor(self):
        """Stop the health monitor thread."""
        self._monitoring = False
        if self._health_monitor_thread:
            self._health_monitor_thread = None
