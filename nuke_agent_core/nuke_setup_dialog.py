"""
core/nuke_setup_dialog.py — NukeAgent Configuration Dialog
===========================================================
A standalone Qt popup for configuring all NukeAgent settings:
  - User identity (name / role)
  - LLM backend + API key (with live connection test)
  - Model selection (coder / planner)
  - Agent mode + orchestration
  - Nuke bridge URL

Writes directly to config.yaml and hot-applies to a live orchestrator instance
without requiring a Nuke restart.
"""
import os
import threading
from typing import Any, Dict, Optional

try:
    from PySide2 import QtCore, QtWidgets, QtGui
except ImportError:
    try:
        from PySide6 import QtCore, QtWidgets, QtGui
    except ImportError:
        raise ImportError("NukeAgent GUI requires PySide2 or PySide6.")

# ── Self-contained path resolution (no imports from 'core') ────────────────────
# This avoids the Hiero 'core' namespace conflict entirely.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))          # core/
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)                       # NukeAgent/
_env_root = os.environ.get("NUKE_AGENT_ROOT", "").strip()
if _env_root:
    _PROJECT_ROOT = os.path.abspath(_env_root)

def config_path():
    return os.path.join(_PROJECT_ROOT, "config.yaml")

# ── Models grouped by provider ─────────────────────────────────────────────────
MODELS_BY_PROVIDER = {
    "openrouter": [
        # OpenRouter uses provider/model format — all providers available
        "google/gemini-2.5-flash-preview",
        "google/gemini-2.5-pro-preview",
        "anthropic/claude-sonnet-4-5",
        "anthropic/claude-opus-4",
        "openai/gpt-4o",
        "openai/gpt-4.1",
        "openai/o3",
        "meta-llama/llama-4-maverick",
        "deepseek/deepseek-r1",
        "mistralai/mistral-large",
        # Free tier
        "openai/gpt-oss-120b:free",
        "google/gemma-4-26b-a4b-it:free",
        "meta-llama/llama-3.3-70b-instruct:free",
    ],
    "claude": [
        "claude-sonnet-4-5",
        "claude-opus-4",
        "claude-3-5-sonnet-latest",
        "claude-3-5-haiku-latest",
    ],
    "gemini": [
        "gemini-2.5-flash-preview",
        "gemini-2.5-pro-preview",
        "gemini-2.0-flash-001",
    ],
    "openai": [
        "gpt-4o",
        "gpt-4.1",
        "o3",
        "o4-mini",
        "gpt-4o-mini",
    ],
    "ollama": [
        "codestral:22b",
        "llama3:latest",
        "mistral:latest",
        "deepseek-coder:latest",
        "qwen2.5-coder:latest",
    ],
}

PROVIDER_LABELS = ["OpenRouter", "Anthropic", "Gemini (Google)", "OpenAI", "Ollama", "Local Embedded (GGUF)"]
PROVIDER_KEYS = ["openrouter", "claude", "gemini", "openai", "ollama", "local_embedded"]

ENV_KEYS_BY_PROVIDER = {
    "openrouter": "OPENROUTER_API_KEY",
    "claude": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "ollama": "OLLAMA_API_KEY",
    "local_embedded": ""
}

MODES = ["auto", "preview", "explain", "copilot"]
ORCHESTRATIONS = ["monolith", "multi", "auto"]

# ── Stylesheet ────────────────────────────────────────────────────────────────
_DIALOG_STYLE = """
QDialog {
    background-color: #1e1e1e;
    color: #e0e0e0;
    font-family: 'Segoe UI', Arial, sans-serif;
    font-size: 10pt;
}
QLabel {
    color: #cccccc;
    font-size: 10pt;
}
QLabel#section_label {
    color: #ff8800;
    font-size: 9pt;
    font-weight: bold;
    letter-spacing: 1px;
    padding-top: 8px;
}
QLabel#status_label {
    font-size: 9pt;
    padding: 4px 8px;
    border-radius: 4px;
}
QLineEdit, QComboBox, QPlainTextEdit {
    background-color: #2a2a2a;
    border: 1px solid #3a3a3a;
    border-radius: 5px;
    color: #ffffff;
    padding: 5px 8px;
    font-size: 10pt;
    selection-background-color: #ff8800;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #ff8800;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #2a2a2a;
    color: #e0e0e0;
    selection-background-color: #ff8800;
    selection-color: #ffffff;
    border: 1px solid #3a3a3a;
    outline: none;
}
QPushButton {
    background-color: #ff8800;
    color: #ffffff;
    font-weight: bold;
    border: none;
    border-radius: 5px;
    padding: 7px 18px;
    font-size: 10pt;
}
QPushButton:hover {
    background-color: #ffa040;
}
QPushButton:pressed {
    background-color: #cc6d00;
}
QPushButton#secondary_btn {
    background-color: #383838;
    color: #cccccc;
}
QPushButton#secondary_btn:hover {
    background-color: #484848;
}
QPushButton#test_btn {
    background-color: #2a4a2a;
    color: #88dd88;
    border: 1px solid #44aa44;
    padding: 5px 12px;
    font-size: 9pt;
    font-weight: normal;
}
QPushButton#test_btn:hover {
    background-color: #3a6a3a;
}
QPushButton#test_btn:disabled {
    background-color: #222222;
    color: #666666;
    border-color: #333333;
}
QFrame#separator {
    color: #333333;
}
QScrollArea {
    border: none;
    background-color: #1e1e1e;
}
QScrollBar:vertical {
    background: #1e1e1e;
    width: 8px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #444444;
    border-radius: 4px;
    min-height: 20px;
}
QScrollBar::handle:vertical:hover {
    background: #ff8800;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""


def _make_separator() -> QtWidgets.QFrame:
    """Horizontal rule that visually separates config sections."""
    line = QtWidgets.QFrame()
    line.setObjectName("separator")
    line.setFrameShape(QtWidgets.QFrame.HLine)
    line.setFrameShadow(QtWidgets.QFrame.Sunken)
    line.setStyleSheet("QFrame { color: #333333; margin: 4px 0; }")
    return line


def _section_label(text: str) -> QtWidgets.QLabel:
    lbl = QtWidgets.QLabel(f"▸  {text.upper()}")
    lbl.setObjectName("section_label")
    return lbl




# ── Background Model Fetcher ───────────────────────────────────────────────────
class OpenRouterModelFetcher(QtCore.QThread):
    fetched = QtCore.Signal(str, list)  # Emits (provider_key, models_list)

    def __init__(self, provider_key: str, url: str = "", api_key: str = "", parent=None):
        super().__init__(parent)
        self.provider_key = provider_key
        self.url = url
        self.api_key = api_key

    def run(self):
        models = []
        try:
            import httpx
            if self.provider_key == "openrouter":
                headers = {}
                if self.api_key:
                    headers["Authorization"] = f"Bearer {self.api_key}"
                r = httpx.get("https://openrouter.ai/api/v1/models", headers=headers, timeout=10.0)
                if r.status_code == 200:
                    data = r.json()
                    raw_models = data.get("data", [])
                    models = [m["id"] for m in raw_models if "id" in m]
                    models.sort()
            elif self.provider_key == "ollama":
                from .backend import OllamaBackend
                models = OllamaBackend.get_available_models(self.url)
        except Exception as e:
            print(f"[NukeAgent Setup] Error fetching models for {self.provider_key}: {e}")
        
        self.fetched.emit(self.provider_key, models)


# ── Main Dialog ────────────────────────────────────────────────────────────────
class NukeAgentSetupDialog(QtWidgets.QDialog):
    """
    Full-featured configuration dialog for NukeAgent.

    Usage:
        dlg = NukeAgentSetupDialog(orchestrator=self.orchestrator, parent=self)
        dlg.exec_()
    """

    #: Emitted after Save & Apply with the updated config dict
    config_saved = QtCore.Signal(dict)

    def __init__(self, orchestrator=None, parent=None):
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._cfg: Dict[str, Any] = {}
        self._test_thread: Optional[threading.Thread] = None
        self._dynamic_models_cache = {}
        self._fetchers = {}

        self.setWindowTitle("NukeAgent  ⚙  Configuration")
        self.setMinimumWidth(520)
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.WindowStaysOnTopHint)
        self.setStyleSheet(_DIALOG_STYLE)

        self._load_config()
        self._build_ui()
        self._populate_fields()

        # Start initial background fetching of models
        self._fetch_models_async("openrouter")
        active_provider = PROVIDER_KEYS[self._provider_combo.currentIndex()]
        if active_provider == "ollama":
            self._fetch_models_async("ollama")

    # ── Config I/O ─────────────────────────────────────────────────────────────

    def _load_config(self):
        """Load config.yaml into self._cfg (safe even if file missing)."""
        try:
            import yaml
            path = config_path()
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    self._cfg = yaml.safe_load(f) or {}
            else:
                self._cfg = {}
        except Exception as e:
            print(f"[NukeAgent Setup] Could not load config.yaml: {e}")
            self._cfg = {}

    def _save_config(self):
        """Persist self._cfg back to config.yaml, preserving structure & comments as best as YAML allows."""
        try:
            import yaml
            path = config_path()
            with open(path, "w", encoding="utf-8") as f:
                yaml.dump(self._cfg, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
            print(f"[NukeAgent Setup] Configuration saved to {path}")
        except Exception as e:
            print(f"[NukeAgent Setup] Failed to save config.yaml: {e}")
            raise

    # ── UI Construction ────────────────────────────────────────────────────────

    def _build_ui(self):
        root_layout = QtWidgets.QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ── Header bar ────────────────────────────────────────────────────────
        header = QtWidgets.QWidget()
        header.setStyleSheet("background-color: #141414; padding: 10px 16px;")
        h_layout = QtWidgets.QHBoxLayout(header)
        h_layout.setContentsMargins(16, 10, 16, 10)

        icon_lbl = QtWidgets.QLabel("⚙")
        icon_lbl.setStyleSheet("font-size: 20pt; color: #ff8800;")
        title_lbl = QtWidgets.QLabel("NukeAgent Configuration")
        title_lbl.setStyleSheet("font-size: 13pt; font-weight: bold; color: #ffffff; padding-left: 8px;")
        h_layout.addWidget(icon_lbl)
        h_layout.addWidget(title_lbl)
        h_layout.addStretch()
        root_layout.addWidget(header)

        # ── Scrollable form area ───────────────────────────────────────────────
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

        form_widget = QtWidgets.QWidget()
        form_widget.setStyleSheet("background-color: #1e1e1e;")
        self._form = QtWidgets.QFormLayout(form_widget)
        self._form.setContentsMargins(24, 16, 24, 16)
        self._form.setSpacing(8)
        self._form.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self._form.setFieldGrowthPolicy(QtWidgets.QFormLayout.ExpandingFieldsGrow)

        self._build_identity_section()
        self._build_backend_section()
        self._build_models_section()
        self._build_agent_section()
        self._build_bridge_section()

        scroll.setWidget(form_widget)
        root_layout.addWidget(scroll, 1)

        # ── Status bar ────────────────────────────────────────────────────────
        self._status_lbl = QtWidgets.QLabel("")
        self._status_lbl.setObjectName("status_label")
        self._status_lbl.setAlignment(QtCore.Qt.AlignCenter)
        self._status_lbl.setVisible(False)

        status_bar = QtWidgets.QWidget()
        status_bar.setStyleSheet("background-color: #141414; padding: 4px 16px;")
        sb_layout = QtWidgets.QHBoxLayout(status_bar)
        sb_layout.setContentsMargins(16, 4, 16, 4)
        sb_layout.addWidget(self._status_lbl)
        root_layout.addWidget(status_bar)

        # ── Button row ────────────────────────────────────────────────────────
        btn_bar = QtWidgets.QWidget()
        btn_bar.setStyleSheet("background-color: #181818; padding: 10px 16px;")
        btn_layout = QtWidgets.QHBoxLayout(btn_bar)
        btn_layout.setContentsMargins(16, 10, 16, 10)
        btn_layout.setSpacing(10)

        cancel_btn = QtWidgets.QPushButton("Cancel")
        cancel_btn.setObjectName("secondary_btn")
        cancel_btn.clicked.connect(self.reject)

        self._save_btn = QtWidgets.QPushButton("  💾  Save & Apply")
        self._save_btn.clicked.connect(self._on_save)

        btn_layout.addStretch()
        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(self._save_btn)
        root_layout.addWidget(btn_bar)

    # ── Section builders ───────────────────────────────────────────────────────

    def _add_section(self, title: str):
        self._form.addRow(_make_separator())
        self._form.addRow(_section_label(title))

    def _build_identity_section(self):
        self._add_section("Identity")
        self._name_edit = QtWidgets.QLineEdit()
        self._name_edit.setPlaceholderText("e.g. Nikhil Srivastwa")
        self._form.addRow("Your Name:", self._name_edit)

        self._role_edit = QtWidgets.QLineEdit()
        self._role_edit.setPlaceholderText("e.g. Senior VFX Compositor & TD")
        self._form.addRow("Your Role:", self._role_edit)

    def _build_backend_section(self):
        self._add_section("Backend & API Key")

        self._provider_combo = QtWidgets.QComboBox()
        self._provider_combo.addItems(PROVIDER_LABELS)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        self._form.addRow("Provider:", self._provider_combo)

        # API key row: masked field + test button side by side
        api_row = QtWidgets.QHBoxLayout()
        api_row.setSpacing(8)
        self._api_key_edit = QtWidgets.QLineEdit()
        self._api_key_edit.setPlaceholderText("sk-or-v1-…  (stored in config.yaml)")
        self._api_key_edit.setEchoMode(QtWidgets.QLineEdit.Password)
        self._api_key_edit.textChanged.connect(self._clear_status)

        self._show_key_btn = QtWidgets.QPushButton("👁")
        self._show_key_btn.setObjectName("secondary_btn")
        self._show_key_btn.setFixedWidth(34)
        self._show_key_btn.setToolTip("Toggle visibility")
        self._show_key_btn.setCheckable(True)
        self._show_key_btn.toggled.connect(self._toggle_key_visibility)

        self._test_btn = QtWidgets.QPushButton("Test ✓")
        self._test_btn.setObjectName("test_btn")
        self._test_btn.setFixedWidth(68)
        self._test_btn.setToolTip("Verify the API key with a quick connection test")
        self._test_btn.clicked.connect(self._on_test_connection)

        api_row.addWidget(self._api_key_edit, 1)
        api_row.addWidget(self._show_key_btn)
        api_row.addWidget(self._test_btn)
        self._form.addRow("API Key:", api_row)

        # Ollama URL (shown only for Ollama)
        self._ollama_url_edit = QtWidgets.QLineEdit()
        self._ollama_url_edit.setPlaceholderText("http://localhost:11434")
        self._ollama_url_edit.editingFinished.connect(self._on_ollama_url_changed)
        self._ollama_url_row_label = QtWidgets.QLabel("Ollama URL:")
        self._form.addRow(self._ollama_url_row_label, self._ollama_url_edit)
        self._ollama_url_row_label.setVisible(False)
        self._ollama_url_edit.setVisible(False)

        # Local Embedded settings (shown only for local_embedded)
        # Model path (with browse button)
        path_layout = QtWidgets.QHBoxLayout()
        self._local_model_path_edit = QtWidgets.QLineEdit()
        self._local_model_path_edit.setPlaceholderText("C:/path/to/model.gguf")
        self._local_model_path_browse = QtWidgets.QPushButton("Browse...")
        self._local_model_path_browse.setObjectName("secondary_btn")
        self._local_model_path_browse.clicked.connect(self._on_browse_local_model)
        path_layout.addWidget(self._local_model_path_edit, 1)
        path_layout.addWidget(self._local_model_path_browse)
        self._local_model_path_row_label = QtWidgets.QLabel("Model GGUF Path:")
        
        self._form.addRow(self._local_model_path_row_label, path_layout)
        self._local_model_path_row_label.setVisible(False)
        self._local_model_path_edit.setVisible(False)
        self._local_model_path_browse.setVisible(False)

        # Context length
        self._local_ctx_edit = QtWidgets.QLineEdit()
        self._local_ctx_edit.setPlaceholderText("4096")
        self._local_ctx_row_label = QtWidgets.QLabel("Context Length:")
        self._form.addRow(self._local_ctx_row_label, self._local_ctx_edit)
        self._local_ctx_row_label.setVisible(False)
        self._local_ctx_edit.setVisible(False)

        # GPU offload layers
        self._local_gpu_edit = QtWidgets.QLineEdit()
        self._local_gpu_edit.setPlaceholderText("-1 for all, 0 for CPU only")
        self._local_gpu_row_label = QtWidgets.QLabel("GPU Layers:")
        self._form.addRow(self._local_gpu_row_label, self._local_gpu_edit)
        self._local_gpu_row_label.setVisible(False)
        self._local_gpu_edit.setVisible(False)

    def _build_models_section(self):
        self._add_section("Model Selection")

        self._coder_combo = QtWidgets.QComboBox()
        self._coder_combo.setMinimumWidth(300)
        self._form.addRow("Coder Model:", self._coder_combo)

        same_row = QtWidgets.QHBoxLayout()
        self._same_as_coder_cb = QtWidgets.QCheckBox("Same as Coder")
        self._same_as_coder_cb.setStyleSheet("color: #aaaaaa; font-size: 9pt;")
        self._same_as_coder_cb.setChecked(True)
        self._same_as_coder_cb.toggled.connect(self._on_same_as_coder_toggled)
        same_row.addWidget(self._same_as_coder_cb)
        same_row.addStretch()

        self._planner_combo = QtWidgets.QComboBox()
        self._planner_combo.setMinimumWidth(300)
        self._planner_combo.setVisible(False)
        self._form.addRow("Planner Model:", self._planner_combo)
        self._form.addRow("", same_row)

    def _build_agent_section(self):
        self._add_section("Agent Behaviour")

        self._mode_combo = QtWidgets.QComboBox()
        self._mode_combo.addItems([m.capitalize() for m in MODES])
        self._form.addRow("Mode:", self._mode_combo)

        self._orch_combo = QtWidgets.QComboBox()
        self._orch_combo.addItems([o.capitalize() for o in ORCHESTRATIONS])
        self._form.addRow("Orchestration:", self._orch_combo)

    def _build_bridge_section(self):
        self._add_section("Nuke Bridge")

        self._bridge_url_edit = QtWidgets.QLineEdit()
        self._bridge_url_edit.setPlaceholderText("http://127.0.0.1:9876")
        self._form.addRow("Bridge URL:", self._bridge_url_edit)

        hint = QtWidgets.QLabel("The HTTP bridge started by nuke_bridge.py inside Nuke.")
        hint.setStyleSheet("color: #666666; font-size: 8pt;")
        self._form.addRow("", hint)

    # ── Field population ───────────────────────────────────────────────────────

    def _populate_fields(self):
        cfg = self._cfg

        # Identity
        user = cfg.get("user", {})
        self._name_edit.setText(
            os.environ.get(user.get("name_env", "NUKE_USER_NAME"), "").strip()
            or user.get("name", "")
        )
        self._role_edit.setText(
            os.environ.get(user.get("role_env", "NUKE_USER_ROLE"), "").strip()
            or user.get("role", "")
        )

        # Provider
        backend_type = cfg.get("backend", {}).get("type", "openrouter")
        if backend_type in PROVIDER_KEYS:
            self._provider_combo.setCurrentIndex(PROVIDER_KEYS.index(backend_type))

        # API key (from env or config)
        provider_key = PROVIDER_KEYS[self._provider_combo.currentIndex()]
        sec = cfg.get(provider_key, {})
        env_key_name = sec.get("api_key_env", ENV_KEYS_BY_PROVIDER.get(provider_key, ""))
        api_key = os.environ.get(env_key_name, "").strip() or (sec.get("api_key") or "")
        self._api_key_edit.setText(api_key)

        # Models — populate dropdowns for the active provider first
        provider_key = PROVIDER_KEYS[self._provider_combo.currentIndex()]
        self._refresh_model_combos(provider_key)

        default_models = MODELS_BY_PROVIDER.get(provider_key, [""])
        if provider_key == "openrouter":
            or_models = cfg.get("openrouter", {}).get("models", {})
            coder = or_models.get("coder", default_models[0] if default_models else "")
            planner = or_models.get("planner", coder)
        else:
            sec = cfg.get(provider_key, {})
            coder = sec.get("model", default_models[0] if default_models else "")
            planner = coder

        # Select the configured model (add it if not in the standard list)
        idx = self._coder_combo.findText(coder)
        if idx < 0 and coder:
            self._coder_combo.insertItem(0, coder)
            idx = 0
        self._coder_combo.setCurrentIndex(max(idx, 0))

        same = (planner == coder or not planner)
        self._same_as_coder_cb.setChecked(same)
        self._planner_combo.setVisible(not same)
        if not same:
            pidx = self._planner_combo.findText(planner)
            if pidx < 0 and planner:
                self._planner_combo.insertItem(0, planner)
                pidx = 0
            self._planner_combo.setCurrentIndex(max(pidx, 0))

        # Agent
        mode = cfg.get("mode", "auto").lower()
        if mode in MODES:
            self._mode_combo.setCurrentIndex(MODES.index(mode))

        orch = cfg.get("orchestration", "monolith").lower()
        if orch in ORCHESTRATIONS:
            self._orch_combo.setCurrentIndex(ORCHESTRATIONS.index(orch))

        # Bridge
        bridge_url = cfg.get("nuke_bridge", {}).get("url", "http://127.0.0.1:9876")
        self._bridge_url_edit.setText(bridge_url)

        # Ollama
        ollama_url = cfg.get("ollama", {}).get("url", "")
        self._ollama_url_edit.setText(ollama_url)

        # Local Embedded
        le_cfg = cfg.get("local_embedded", {})
        model_path = le_cfg.get("model_path", "")
        if not model_path:
            try:
                from .routing.router import get_default_local_model_path
                model_path = get_default_local_model_path()
            except Exception:
                pass
        self._local_model_path_edit.setText(model_path)
        self._local_ctx_edit.setText(str(le_cfg.get("context_length", "4096")))
        self._local_gpu_edit.setText(str(le_cfg.get("gpu_layers", "-1")))

        self._on_provider_changed(self._provider_combo.currentIndex())

    # ── Slot handlers ──────────────────────────────────────────────────────────

    def _on_browse_local_model(self):
        default_dir = ""
        try:
            from .routing.router import get_default_local_model_path
            default_path = get_default_local_model_path()
            if default_path:
                default_dir = os.path.dirname(default_path)
        except Exception:
            pass

        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Select GGUF Model", default_dir, "GGUF Models (*.gguf);;All Files (*)"
        )
        if filename:
            self._local_model_path_edit.setText(filename)

    def _on_provider_changed(self, index: int):
        provider_key = PROVIDER_KEYS[index]
        is_ollama = provider_key == "ollama"
        is_local = provider_key == "local_embedded"

        self._ollama_url_row_label.setVisible(is_ollama)
        self._ollama_url_edit.setVisible(is_ollama)

        self._local_model_path_row_label.setVisible(is_local)
        self._local_model_path_edit.setVisible(is_local)
        self._local_model_path_browse.setVisible(is_local)
        self._local_ctx_row_label.setVisible(is_local)
        self._local_ctx_edit.setVisible(is_local)
        self._local_gpu_row_label.setVisible(is_local)
        self._local_gpu_edit.setVisible(is_local)

        # Disable standard model combos for Local Embedded since the file path itself defines the model
        self._coder_combo.setEnabled(not is_local)
        self._planner_combo.setEnabled(not is_local)
        self._same_as_coder_cb.setEnabled(not is_local)

        # API key not needed for Ollama or Local Embedded
        self._api_key_edit.setEnabled(not is_ollama and not is_local)
        self._test_btn.setEnabled(not is_ollama and not is_local)

        # Update the API key field hint/value for the selected provider
        sec = self._cfg.get(provider_key, {})
        env_key_name = sec.get("api_key_env", ENV_KEYS_BY_PROVIDER.get(provider_key, ""))
        api_key = os.environ.get(env_key_name, "").strip() or (sec.get("api_key") or "")
        self._api_key_edit.setText(api_key)
        self._api_key_edit.setPlaceholderText(f"{env_key_name}  (or paste key directly)" if env_key_name else "Not applicable for this provider")
        self._clear_status()

        # Refresh model dropdowns to show only this provider's models
        self._refresh_model_combos(provider_key)

        # Trigger background fetch to update the list dynamically
        if provider_key in ["openrouter", "ollama"]:
            self._fetch_models_async(provider_key)

    def _refresh_model_combos(self, provider_key: str):
        """Repopulate coder and planner dropdowns with models for the selected provider."""
        models = self._dynamic_models_cache.get(provider_key)
        if not models:
            models = list(MODELS_BY_PROVIDER.get(provider_key, []))
        else:
            models = list(models)  # copy list

        # Preserve the currently selected model
        prev_coder = self._coder_combo.currentText().strip()
        prev_planner = self._planner_combo.currentText().strip()

        # If previous selections are not in the list, preserve them by adding them to the top
        if prev_coder and prev_coder not in models:
            models.insert(0, prev_coder)

        self._coder_combo.blockSignals(True)
        self._coder_combo.clear()
        self._coder_combo.addItems(models)
        idx = self._coder_combo.findText(prev_coder)
        self._coder_combo.setCurrentIndex(max(idx, 0))
        self._coder_combo.blockSignals(False)

        planner_models = list(models)
        if prev_planner and prev_planner not in planner_models:
            planner_models.insert(0, prev_planner)

        self._planner_combo.blockSignals(True)
        self._planner_combo.clear()
        self._planner_combo.addItems(planner_models)
        idx = self._planner_combo.findText(prev_planner)
        self._planner_combo.setCurrentIndex(max(idx, 0))
        self._planner_combo.blockSignals(False)

    def _fetch_models_async(self, provider_key: str):
        """Start a background thread to fetch models for the provider if not already fetching."""
        if provider_key not in ["openrouter", "ollama"]:
            return

        if provider_key in self._fetchers and self._fetchers[provider_key].isRunning():
            return

        url = ""
        api_key = ""
        if provider_key == "ollama":
            url = self._ollama_url_edit.text().strip() or "http://localhost:11434"
        elif provider_key == "openrouter":
            api_key = self._api_key_edit.text().strip()
            if not api_key:
                sec = self._cfg.get("openrouter", {})
                env_key_name = sec.get("api_key_env", "OPENROUTER_API_KEY")
                api_key = os.environ.get(env_key_name, "").strip() or (sec.get("api_key") or "")

        fetcher = OpenRouterModelFetcher(provider_key, url=url, api_key=api_key)
        fetcher.fetched.connect(self._on_models_fetched)
        self._fetchers[provider_key] = fetcher
        fetcher.start()

    @QtCore.Slot(str, list)
    def _on_models_fetched(self, provider_key: str, models: list):
        if models:
            self._dynamic_models_cache[provider_key] = models
            # If the fetched provider is currently selected, update the combo boxes
            current_provider = PROVIDER_KEYS[self._provider_combo.currentIndex()]
            if current_provider == provider_key:
                self._refresh_model_combos(provider_key)
        
        # Clean up reference
        if provider_key in self._fetchers:
            self._fetchers.pop(provider_key, None)

    def _on_ollama_url_changed(self):
        current_provider = PROVIDER_KEYS[self._provider_combo.currentIndex()]
        if current_provider == "ollama":
            self._dynamic_models_cache.pop("ollama", None)
            self._fetch_models_async("ollama")

    def _toggle_key_visibility(self, checked: bool):
        if checked:
            self._api_key_edit.setEchoMode(QtWidgets.QLineEdit.Normal)
            self._show_key_btn.setText("🔒")
        else:
            self._api_key_edit.setEchoMode(QtWidgets.QLineEdit.Password)
            self._show_key_btn.setText("👁")

    def _on_same_as_coder_toggled(self, checked: bool):
        self._planner_combo.setVisible(not checked)

    def _clear_status(self):
        self._status_lbl.setVisible(False)

    def _show_status(self, msg: str, ok: bool):
        color = "#44cc44" if ok else "#ff5555"
        bg = "#1a2e1a" if ok else "#2e1a1a"
        self._status_lbl.setStyleSheet(
            f"color: {color}; background-color: {bg}; border-radius: 4px; padding: 4px 10px;"
        )
        self._status_lbl.setText(msg)
        self._status_lbl.setVisible(True)

    # ── Connection test ────────────────────────────────────────────────────────

    def _on_test_connection(self):
        api_key = self._api_key_edit.text().strip()
        if not api_key:
            self._show_status("⚠  No API key entered.", ok=False)
            return

        provider_key = PROVIDER_KEYS[self._provider_combo.currentIndex()]
        self._test_btn.setEnabled(False)
        self._test_btn.setText("Testing…")
        self._show_status("🔄  Connecting…", ok=True)

        def _test():
            try:
                import httpx
                if provider_key == "openrouter":
                    url = "https://openrouter.ai/api/v1/models"
                    headers = {"Authorization": f"Bearer {api_key}"}
                    r = httpx.get(url, headers=headers, timeout=8)
                elif provider_key == "openai":
                    url = "https://api.openai.com/v1/models"
                    headers = {"Authorization": f"Bearer {api_key}"}
                    r = httpx.get(url, headers=headers, timeout=8)
                elif provider_key == "claude":
                    url = "https://api.anthropic.com/v1/models"
                    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
                    r = httpx.get(url, headers=headers, timeout=8)
                elif provider_key == "gemini":
                    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
                    r = httpx.get(url, timeout=8)
                else:
                    # Ollama — test local reachability
                    url = self._ollama_url_edit.text().strip() or "http://localhost:11434"
                    r = httpx.get(f"{url.rstrip('/')}/api/tags", timeout=5)

                success = r.status_code in (200, 201)
                msg = f"✓  Connected  (HTTP {r.status_code})" if success else f"✗  HTTP {r.status_code}"
            except Exception as e:
                success = False
                msg = f"✗  {type(e).__name__}: {e}"

            # Update UI on main thread
            QtCore.QMetaObject.invokeMethod(
                self, "_on_test_result",
                QtCore.Qt.QueuedConnection,
                QtCore.Q_ARG(str, msg),
                QtCore.Q_ARG(bool, success),
            )

        self._test_thread = threading.Thread(target=_test, daemon=True)
        self._test_thread.start()

    @QtCore.Slot(str, bool)
    def _on_test_result(self, msg: str, ok: bool):
        self._show_status(msg, ok=ok)
        self._test_btn.setEnabled(True)
        self._test_btn.setText("Test ✓")

    # ── Save & Apply ───────────────────────────────────────────────────────────

    def _on_save(self):
        self._save_btn.setEnabled(False)
        self._save_btn.setText("Saving…")
        try:
            self._collect_values()
            self._save_config()
            self._apply_live()
            self.config_saved.emit(self._cfg)
            self._show_status("✓  Configuration saved and applied.", ok=True)
            # Brief delay then close
            QtCore.QTimer.singleShot(900, self.accept)
        except Exception as e:
            self._show_status(f"✗  Save failed: {e}", ok=False)
            self._save_btn.setEnabled(True)
            self._save_btn.setText("  💾  Save & Apply")

    def _collect_values(self):
        """Read all widget values back into self._cfg."""
        cfg = self._cfg

        # Identity
        if "user" not in cfg:
            cfg["user"] = {}
        cfg["user"]["name"] = self._name_edit.text().strip()
        cfg["user"]["role"] = self._role_edit.text().strip()

        # Backend
        provider_key = PROVIDER_KEYS[self._provider_combo.currentIndex()]
        if "backend" not in cfg:
            cfg["backend"] = {}
        cfg["backend"]["type"] = provider_key

        # API key — stored under the correct provider section
        api_key = self._api_key_edit.text().strip()
        if provider_key not in cfg:
            cfg[provider_key] = {}
        cfg[provider_key]["api_key"] = api_key

        # Models (always store under openrouter.models; other backends use their own key)
        coder = self._coder_combo.currentText().strip()
        planner = coder if self._same_as_coder_cb.isChecked() else self._planner_combo.currentText().strip()
        if "openrouter" not in cfg:
            cfg["openrouter"] = {}
        if "models" not in cfg["openrouter"]:
            cfg["openrouter"]["models"] = {}
        cfg["openrouter"]["models"]["coder"] = coder
        cfg["openrouter"]["models"]["planner"] = planner
        cfg["openrouter"]["models"]["validator"] = coder
        cfg["openrouter"]["models"]["vision"] = coder

        # Save model under direct provider section if not openrouter
        if provider_key != "openrouter":
            if provider_key not in cfg:
                cfg[provider_key] = {}
            if provider_key == "local_embedded":
                model_path = self._local_model_path_edit.text().strip()
                cfg[provider_key]["model"] = os.path.basename(model_path) if model_path else "local-embedded"
            else:
                cfg[provider_key]["model"] = coder

        # Ollama model and URL
        if provider_key == "ollama":
            if "ollama" not in cfg:
                cfg["ollama"] = {}
            cfg["ollama"]["url"] = self._ollama_url_edit.text().strip()

        # Local Embedded settings
        if provider_key == "local_embedded":
            if "local_embedded" not in cfg:
                cfg["local_embedded"] = {}
            cfg["local_embedded"]["model_path"] = self._local_model_path_edit.text().strip()
            ctx = self._local_ctx_edit.text().strip()
            cfg["local_embedded"]["context_length"] = int(ctx) if ctx.isdigit() else 4096
            gpu = self._local_gpu_edit.text().strip()
            try:
                cfg["local_embedded"]["gpu_layers"] = int(gpu)
            except ValueError:
                cfg["local_embedded"]["gpu_layers"] = -1

        # Agent
        cfg["mode"] = MODES[self._mode_combo.currentIndex()]
        cfg["orchestration"] = ORCHESTRATIONS[self._orch_combo.currentIndex()]

        # Bridge
        if "nuke_bridge" not in cfg:
            cfg["nuke_bridge"] = {}
        cfg["nuke_bridge"]["url"] = self._bridge_url_edit.text().strip()

    def _apply_live(self):
        """Hot-apply new settings to a running orchestrator (no Nuke restart)."""
        orc = self._orchestrator
        if orc is None:
            return
        try:
            # Re-sync configuration and clear cached backends to force recreation
            orc.router.config = self._cfg
            orc.router.clear_cache()
            orc.manager.backend = orc.router.get_backend()
            print("[NukeAgent Setup] Hot-applied new LLM backend configuration live.")
        except Exception as e:
            print(f"[NukeAgent Setup] Could not hot-apply backend settings live: {e}")
        try:
            mode = self._cfg.get("mode", "auto")
            orc.set_mode(mode)
        except Exception as e:
            print(f"[NukeAgent Setup] Could not set mode live: {e}")

    # ── Public helpers ─────────────────────────────────────────────────────────

    def active_model(self) -> str:
        return self._coder_combo.currentText().strip()

    def active_mode(self) -> str:
        return MODES[self._mode_combo.currentIndex()]
