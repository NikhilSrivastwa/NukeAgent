"""
core/nuke_gui.py — Native Nuke GUI Chat Box Panel
==================================================
Dockable Qt panel implementing a conversational and auto-execution chat box
directly inside Nuke's user interface.

The panel is intentionally kept minimal — all configuration (API key, model
selection, user identity, agent mode) is handled by the Setup Dialog accessed
via the ⚙ gear button in the toolbar.
"""
import re
import sys
import os
import traceback
import threading
try:
    import nuke
except ImportError:
    nuke = None

# Dynamically import PySide2 or PySide6 depending on Nuke version
try:
    from PySide2 import QtCore, QtWidgets, QtGui
except ImportError:
    try:
        from PySide6 import QtCore, QtWidgets, QtGui
    except ImportError:
        raise ImportError("NukeAgent GUI requires PySide2 or PySide6.")


# ── Markdown to HTML conversion for rich text browser ────────────────────────
def markdown_to_html(text: str) -> str:
    """Lightweight, self-contained Markdown-to-HTML parser for Qt rendering."""
    if not text:
        return ""
    # Escape HTML tags first
    html = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    # Headers
    html = re.sub(r"^### (.*?)$", r"<h3>\1</h3>", html, flags=re.MULTILINE)
    html = re.sub(r"^## (.*?)$",  r"<h2>\1</h2>", html, flags=re.MULTILINE)
    html = re.sub(r"^# (.*?)$",   r"<h1>\1</h1>", html, flags=re.MULTILINE)

    # Bold / Italic
    html = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", html)
    html = re.sub(r"__(.*?)__",     r"<b>\1</b>", html)
    html = re.sub(r"\*(.*?)\*",     r"<i>\1</i>", html)
    html = re.sub(r"_(.*?)_",       r"<i>\1</i>", html)

    # Code blocks (``` ... ```)
    html = re.sub(
        r"```(.*?)\n(.*?)\n```",
        r"<pre style='background-color:#1e1e1e;padding:6px;color:#d4d4d4;"
        r"font-family:monospace;border-radius:4px;'>\2</pre>",
        html, flags=re.DOTALL,
    )

    # Inline code
    html = re.sub(
        r"`(.*?)`",
        r"<code style='background-color:#1e1e1e;color:#ff8800;"
        r"font-family:monospace;padding:2px;'>\1</code>",
        html,
    )

    # Bullet points
    html = re.sub(r"^[-\*] (.*?)$", r"<li>\1</li>", html, flags=re.MULTILINE)

    # Line breaks
    html = html.replace("\n", "<br>")
    return html


def format_chat_bubble(sender: str, message: str) -> str:
    """Format chat bubbles with rich CSS styling matching Nuke's dark palette."""
    html_msg = markdown_to_html(message)
    if sender == "You":
        return f"""
        <div style='margin: 6px 0; text-align: right;'>
            <div style='display: inline-block; background-color: #2a3c54; color: #ffffff;
                        border-radius: 8px; border-bottom-right-radius: 2px; padding: 8px 12px; max-width: 85%;
                        text-align: left; font-family: "Segoe UI", sans-serif; font-size: 10pt; line-height: 1.3;'>
                <b style='color: #8bb2e6; font-size: 9pt;'>You</b><br>{html_msg}
            </div>
        </div>
        """
    else:
        return f"""
        <div style='margin: 6px 0; text-align: left;'>
            <div style='display: inline-block; background-color: #262629; color: #e2e2e7;
                        border: 1px solid #38383b; border-radius: 8px; border-top-left-radius: 2px; padding: 8px 12px;
                        max-width: 85%; font-family: "Segoe UI", sans-serif; font-size: 10pt; line-height: 1.3;'>
                <b style='color: #ffa33b; font-size: 9pt;'>Agent</b><br>{html_msg}
            </div>
        </div>
        """


def get_nuke_main_window():
    """Locate Nuke's main window widget to set as parent for dialog boxes."""
    for widget in QtWidgets.QApplication.topLevelWidgets():
        if widget.metaObject().className() == "Foundry::UI::MainWindow":
            return widget
    return None


# ── Background Worker Thread ──────────────────────────────────────────────────
class AgentWorker(QtCore.QThread):
    finished_signal    = QtCore.Signal(str)
    error_signal       = QtCore.Signal(str)
    intermediate_signal = QtCore.Signal(str)
    consent_requested_signal = QtCore.Signal(object)

    def __init__(self, orchestrator, user_msg: str):
        super(AgentWorker, self).__init__()
        self.orchestrator = orchestrator
        self.user_msg = user_msg
        
        self.consent_event = threading.Event()
        self.consent_response = "no"

        self.orchestrator.manager.consent_callback = self.worker_consent_callback
        self.orchestrator.manager.intermediate_callback = (
            lambda text: self.intermediate_signal.emit(text)
        )

    def worker_consent_callback(self, tool_data) -> str:
        self.consent_event.clear()
        self.consent_response = "no"
        self.consent_requested_signal.emit(tool_data)
        
        # Block worker thread until GUI thread sets the event
        self.consent_event.wait()
        return self.consent_response

    def run(self):
        try:
            # Check if this is a session command (e.g., /skills, /model, /help)
            cmd_res = self.orchestrator.handle_session_command(self.user_msg)
            if cmd_res is not None:
                self.finished_signal.emit(cmd_res)
                return

            response = self.orchestrator.run_turn(self.user_msg)
            self.finished_signal.emit(response)
        except Exception as e:
            err_trace = traceback.format_exc()
            self.error_signal.emit(f"{str(e)}\n\n{err_trace}")


# ── Custom Event Filter for sending on Enter ──────────────────────────────────
class KeyPressFilter(QtCore.QObject):
    def __init__(self, parent):
        super(KeyPressFilter, self).__init__(parent)
        self.parent_widget = parent

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.KeyPress:
            if event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
                if not (event.modifiers() & QtCore.Qt.ShiftModifier):
                    self.parent_widget.send_message()
                    return True
        return super(KeyPressFilter, self).eventFilter(obj, event)


# ── Main Chat Panel Widget ────────────────────────────────────────────────────
class NukeAgentChatPanel(QtWidgets.QWidget):
    def __init__(self):
        super(NukeAgentChatPanel, self).__init__()
        self.orchestrator = None
        self.worker = None
        self._init_orchestrator()
        self._setup_ui()

        # Auto-launch setup dialog if no API key is configured
        if self._needs_setup():
            QtCore.QTimer.singleShot(500, self.open_setup_dialog)

    # ── Orchestrator init ─────────────────────────────────────────────────────

    def _init_orchestrator(self):
        self.orchestrator = None
        try:
            from .cli import load_config_from_args
            from .factory import build_from_config

            class DummyArgs:
                config = None
                non_interactive = True
                mode = None
                orchestration = None
                nuke_bridge_url = None
                comfy_api_url = None
                comfy_view_url = None
                comfy_workflow = None
                verbose = False

            cfg = load_config_from_args(DummyArgs())
            self.orchestrator = build_from_config(config=cfg)
        except Exception as e:
            print(f"[NukeAgent GUI] Error loading config: {e}")
            import traceback
            traceback.print_exc()

    def _needs_setup(self) -> bool:
        """Return True if the API key appears to be unconfigured."""
        if self.orchestrator is None:
            return True
        try:
            cfg = self.orchestrator.config
            backend_type = cfg.get("backend", {}).get("type", "openrouter")
            if backend_type == "ollama":
                return False
            sec = cfg.get(backend_type, {})
            env_key = sec.get("api_key_env", f"{backend_type.upper()}_API_KEY")
            api_key = (
                os.environ.get(env_key, "").strip()
                or (sec.get("api_key") or "").strip()
            )
            return not api_key
        except Exception:
            return True

    # ── UI Setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setWindowTitle("Nuke Agent Chat")
        self.resize(400, 520)

        self.setStyleSheet("""
            QWidget {
                background-color: #1f1f22;
                color: #e2e2e7;
                font-family: 'Segoe UI', Arial, sans-serif;
                font-size: 10pt;
            }
            QTextBrowser {
                background-color: #151517;
                border: 1px solid #2d2d30;
                border-radius: 6px;
                padding: 10px;
            }
            QPlainTextEdit {
                background-color: #151517;
                border: 1px solid #2d2d30;
                border-radius: 6px;
                color: #ffffff;
                padding: 8px;
            }
            QPlainTextEdit:focus {
                border: 1px solid #e66700;
            }
            QPushButton {
                background-color: #e66700;
                color: #ffffff;
                font-weight: bold;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
            }
            QPushButton:hover { background-color: #ff7d1a; }
            QPushButton:pressed { background-color: #cc5b00; }
            QPushButton:disabled {
                background-color: #2d2d30;
                color: #5d5d61;
            }
            QPushButton#cancel_btn {
                background-color: #3a3a3d;
                color: #e2e2e7;
            }
            QPushButton#cancel_btn:hover { background-color: #4a4a4f; }
            QPushButton#cancel_btn:pressed { background-color: #2c2c2f; }
            QPushButton#cancel_btn:disabled {
                background-color: #2d2d30;
                color: #5d5d61;
            }
            QPushButton#gear_btn, QPushButton#clear_btn {
                background-color: transparent;
                color: #a0a0a5;
                font-size: 10pt;
                border: 1px solid #2d2d30;
                border-radius: 6px;
                padding: 2px 8px;
            }
            QPushButton#gear_btn:hover, QPushButton#clear_btn:hover {
                background-color: #2d2d30;
                color: #e66700;
                border-color: #e66700;
            }
            QProgressBar {
                border: none;
                background-color: #151517;
                border-radius: 1px;
            }
            QProgressBar::chunk {
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #e66700, stop:1 #ffa33b);
                border-radius: 1px;
            }
            QScrollBar:vertical {
                border: none;
                background: #151517;
                width: 8px;
                margin: 0px;
            }
            QScrollBar::handle:vertical {
                background: #3a3a3d;
                min-height: 20px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical:hover {
                background: #4a4a4f;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                border: none;
                background: none;
                height: 0px;
            }
            QScrollBar:horizontal {
                border: none;
                background: #151517;
                height: 8px;
                margin: 0px;
            }
            QScrollBar::handle:horizontal {
                background: #3a3a3d;
                min-width: 20px;
                border-radius: 4px;
            }
            QScrollBar::handle:horizontal:hover {
                background: #4a4a4f;
            }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
                border: none;
                background: none;
                width: 0px;
            }
        """)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # ── Toolbar ───────────────────────────────────────────────────────────
        toolbar = QtWidgets.QHBoxLayout()
        toolbar.setSpacing(6)

        # Status indicator (read-only: shows current model + mode)
        self._status_lbl = QtWidgets.QLabel()
        self._status_lbl.setStyleSheet(
            "color: #a0a0a5; font-size: 9pt; padding: 2px 6px; "
            "background-color: #151517; border-radius: 4px; border: 1px solid #2d2d30;"
        )
        self._update_status_label()

        # Clear button
        clear_btn = QtWidgets.QPushButton("Clear")
        clear_btn.setObjectName("clear_btn")
        clear_btn.setToolTip("Clear Chat History")
        clear_btn.setFixedSize(48, 28)
        clear_btn.clicked.connect(self.clear_chat)

        # ⚙ Gear / Settings button
        gear_btn = QtWidgets.QPushButton("⚙")
        gear_btn.setObjectName("gear_btn")
        gear_btn.setToolTip("Open NukeAgent Configuration")
        gear_btn.setFixedSize(32, 28)
        gear_btn.clicked.connect(self.open_setup_dialog)

        toolbar.addWidget(self._status_lbl, 1)
        toolbar.addWidget(clear_btn)
        toolbar.addWidget(gear_btn)
        main_layout.addLayout(toolbar)

        # ── Progress Bar ──────────────────────────────────────────────────────
        self.progress_bar = QtWidgets.QProgressBar(self)
        self.progress_bar.setFixedHeight(3)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        main_layout.addWidget(self.progress_bar)

        # ── Chat History ──────────────────────────────────────────────────────
        self.chat_history = QtWidgets.QTextBrowser(self)
        self.chat_history.setOpenExternalLinks(True)
        main_layout.addWidget(self.chat_history)

        # ── Consent Widget (Visible only when waiting for approval) ───────────
        self.waiting_for_consent = False
        self.consent_widget = QtWidgets.QWidget(self)
        self.consent_widget.setVisible(False)
        self.consent_widget.setStyleSheet("""
            QWidget {
                background-color: #262629;
                border: 1px solid #3a3a3d;
                border-radius: 6px;
            }
            QLabel {
                font-weight: bold;
                color: #ff8800;
                background-color: transparent;
            }
        """)
        consent_layout = QtWidgets.QHBoxLayout(self.consent_widget)
        consent_layout.setContentsMargins(8, 8, 8, 8)
        consent_layout.setSpacing(8)

        self.consent_lbl = QtWidgets.QLabel("Approve tool execution?", self.consent_widget)
        consent_layout.addWidget(self.consent_lbl, 1)

        self.approve_btn = QtWidgets.QPushButton("Approve (Yes)", self.consent_widget)
        self.approve_btn.setStyleSheet("""
            QPushButton {
                background-color: #2e7d32;
                color: white;
                font-weight: bold;
                border: none;
                border-radius: 4px;
                padding: 6px 12px;
            }
            QPushButton:hover { background-color: #388e3c; }
            QPushButton:pressed { background-color: #1b5e20; }
        """)
        self.approve_btn.clicked.connect(self.approve_action)
        consent_layout.addWidget(self.approve_btn)

        self.deny_btn = QtWidgets.QPushButton("Deny (No)", self.consent_widget)
        self.deny_btn.setStyleSheet("""
            QPushButton {
                background-color: #c62828;
                color: white;
                font-weight: bold;
                border: none;
                border-radius: 4px;
                padding: 6px 12px;
            }
            QPushButton:hover { background-color: #d32f2f; }
            QPushButton:pressed { background-color: #b71c1c; }
        """)
        self.deny_btn.clicked.connect(self.deny_action)
        consent_layout.addWidget(self.deny_btn)

        main_layout.addWidget(self.consent_widget)

        # ── Input Area ────────────────────────────────────────────────────────
        input_layout = QtWidgets.QHBoxLayout()
        input_layout.setSpacing(8)

        self.input_box = QtWidgets.QPlainTextEdit(self)
        self.input_box.setPlaceholderText("Ask NukeAgent something…  (Shift+Enter for newline)")
        self.input_box.setFixedHeight(65)
        self.event_filter = KeyPressFilter(self)
        self.input_box.installEventFilter(self.event_filter)

        btn_layout = QtWidgets.QVBoxLayout()
        btn_layout.setSpacing(4)

        self.send_btn = QtWidgets.QPushButton("Send", self)
        self.send_btn.clicked.connect(self.send_message)

        self.cancel_btn = QtWidgets.QPushButton("Abort", self)
        self.cancel_btn.setObjectName("cancel_btn")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.abort_worker)

        btn_layout.addWidget(self.send_btn)
        btn_layout.addWidget(self.cancel_btn)

        input_layout.addWidget(self.input_box, 1)
        input_layout.addLayout(btn_layout)
        main_layout.addLayout(input_layout)

        # ── Welcome message ───────────────────────────────────────────────────
        user_name = (
            self.orchestrator.settings.user_name()
            if self.orchestrator
            else "Artist"
        )
        welcome = (
            f"Hello **{user_name}**! I am your Nuke TD Assistant. "
            "Let's build some composites! 🚀\n\n"
            "Use **⚙** to configure your API key, model, and mode at any time."
        )
        self.chat_history.append(format_chat_bubble("Agent", welcome))

    # ── Status label helper ───────────────────────────────────────────────────

    def _update_status_label(self, is_thinking=False):
        """Refresh the read-only status bar with current model + mode."""
        model = "not configured"
        mode = "—"
        if self.orchestrator:
            try:
                b = self.orchestrator.router.get_backend()
                raw = getattr(b, "model", "")
                model = raw.split("/")[-1] if raw and "/" in raw else (raw or "not configured")
                mode = getattr(self.orchestrator, "mode", "auto")
            except Exception:
                pass
        status_prefix = "● Thinking..." if is_thinking else "● Idle"
        self._status_lbl.setText(f"{status_prefix}   |   {model}   |   {mode}")

    def clear_chat(self):
        """Clears the chat history pane and resets conversation memory."""
        self.chat_history.clear()
        if self.orchestrator:
            self.orchestrator.messages = []
            user_name = self.orchestrator.settings.user_name() if hasattr(self.orchestrator, "settings") and self.orchestrator.settings else "Artist"
        else:
            user_name = "Artist"
            
        welcome = (
            f"Hello **{user_name}**! I am your Nuke TD Assistant. "
            "Let's build some composites! 🚀\n\n"
            "Use **⚙** to configure your API key, model, and mode at any time."
        )
        self.chat_history.append(format_chat_bubble("Agent", welcome))

    # ── Setup Dialog ──────────────────────────────────────────────────────────

    def open_setup_dialog(self):
        """Open the NukeAgent Configuration dialog."""
        try:
            from .nuke_setup_dialog import NukeAgentSetupDialog
        except Exception as e:
            self.chat_history.append(
                f"<div style='color:#ff5555;'>⚠ Could not open setup dialog: {e}</div>"
            )
            return

        dlg = NukeAgentSetupDialog(orchestrator=self.orchestrator, parent=self)
        dlg.config_saved.connect(self._on_config_saved)
        dlg.exec_()

    def _on_config_saved(self, cfg: dict):
        """Called after the setup dialog saves. Refresh the orchestrator."""
        # Always rebuild the orchestrator so all config changes (backend, keys, models) are loaded
        self._init_orchestrator()
        self._update_status_label()

        model = "not configured"
        if self.orchestrator:
            try:
                b = self.orchestrator.router.get_backend()
                model = getattr(b, "model", "not configured")
            except Exception:
                pass
        short = model.split("/")[-1] if model and "/" in model else model
        mode = cfg.get("mode", "auto")
        self.chat_history.append(
            f"<div style='color:#ff8800; font-size:9pt; margin:4px 0;'>"
            f"⚙ Configuration applied — Model: <b>{short}</b>  |  Mode: <b>{mode}</b>"
            f"</div>"
        )

    # ── Chat logic ────────────────────────────────────────────────────────────

    def send_message(self):
        if not self.orchestrator:
            self.chat_history.append(
                "<span style='color:red;'>⚠ Orchestrator not loaded. "
                "Click ⚙ to configure your API key.</span>"
            )
            return

        if self.waiting_for_consent:
            user_text = self.input_box.toPlainText().strip().lower()
            self.input_box.clear()
            if user_text in ("yes", "y", "approve", "ok", "go"):
                self.approve_action()
            elif user_text in ("no", "n", "deny", "cancel", "stop"):
                self.deny_action()
            else:
                self.chat_history.append(
                    "<div style='color:#a0a0a5; font-size:9pt; margin:4px 0;'>"
                    "⚠ Please click Approve/Deny or type 'yes'/'no'."
                    "</div>"
                )
                self.chat_history.moveCursor(QtGui.QTextCursor.End)
            return

        if self.worker and self.worker.isRunning():
            return

        user_text = self.input_box.toPlainText().strip()
        if not user_text:
            return

        self.chat_history.append(format_chat_bubble("You", user_text))
        self.input_box.clear()

        self.send_btn.setEnabled(False)
        self.input_box.setEnabled(False)
        self.cancel_btn.setEnabled(True)

        self.chat_history.moveCursor(QtGui.QTextCursor.End)

        # Show progress bar and update status label
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(True)
        self._update_status_label(is_thinking=True)

        self.worker = AgentWorker(self.orchestrator, user_text)
        self.worker.finished_signal.connect(self.on_worker_finished)
        self.worker.error_signal.connect(self.on_worker_error)
        self.worker.intermediate_signal.connect(self.on_intermediate_msg)
        self.worker.consent_requested_signal.connect(self.on_consent_requested)
        self.worker.start()

    def on_intermediate_msg(self, text: str):
        self.chat_history.append(format_chat_bubble("Agent", text))
        self.chat_history.moveCursor(QtGui.QTextCursor.End)

    def on_worker_finished(self, response: str):
        self.chat_history.append(format_chat_bubble("Agent", response))
        self.chat_history.moveCursor(QtGui.QTextCursor.End)
        self._reset_ui_state()

    def on_worker_error(self, err_msg: str):
        self.chat_history.append(
            f"<div style='color:#ff5555; margin:8px 0;'><b>Error:</b><br>{err_msg}</div>"
        )
        self.chat_history.moveCursor(QtGui.QTextCursor.End)
        self._reset_ui_state()

    def on_consent_requested(self, tool_data):
        self.waiting_for_consent = True
        self.consent_widget.setVisible(True)

        # Format tool calls for display in chat
        actions = []
        if isinstance(tool_data, list):
            for c in tool_data:
                actions.append(f"• <b>{c.get('tool')}</b>: {c.get('params')}")
        else:
            actions.append(f"• <b>{tool_data.get('tool')}</b>: {tool_data.get('params')}")
        actions_str = "<br>".join(actions)

        msg = (
            f"<b>[Pending Approval]</b> NukeAgent is proposing tool execution:<br>"
            f"{actions_str}<br><br>"
            f"<i>Do you approve execution? (Click buttons below or type 'yes'/'no' in chat)</i>"
        )
        self.chat_history.append(format_chat_bubble("Agent", msg))
        self.chat_history.moveCursor(QtGui.QTextCursor.End)

        # Enable input so user can type yes/no, and focus
        self.input_box.setEnabled(True)
        self.send_btn.setEnabled(True)
        self.input_box.setPlaceholderText("Type 'yes' or 'no' to approve/deny...")
        self.input_box.setFocus()

    def approve_action(self):
        if self.worker:
            self.worker.consent_response = "yes"
            self.worker.consent_event.set()
        self._hide_consent()
        self.chat_history.append("<div style='color:#4caf50; font-size:9pt; margin:4px 0;'>✓ Approved execution.</div>")
        self.chat_history.moveCursor(QtGui.QTextCursor.End)

    def deny_action(self):
        if self.worker:
            self.worker.consent_response = "no"
            self.worker.consent_event.set()
        self._hide_consent()
        self.chat_history.append("<div style='color:#f44336; font-size:9pt; margin:4px 0;'>✗ Denied execution.</div>")
        self.chat_history.moveCursor(QtGui.QTextCursor.End)

    def _hide_consent(self):
        self.waiting_for_consent = False
        self.consent_widget.setVisible(False)
        self.input_box.setPlaceholderText("Ask NukeAgent something…  (Shift+Enter for newline)")
        
        # If worker is still running, keep input disabled so they can't interrupt
        if self.worker and self.worker.isRunning():
            self.input_box.setEnabled(False)
            self.send_btn.setEnabled(False)

    def abort_worker(self):
        if self.worker and self.worker.isRunning():
            self.worker.terminate()
            self.worker.wait()
            self.chat_history.append(
                "<div style='color:#ff8800; font-size:10pt; margin:8px 0;'>"
                "⚠️ Generation cancelled by user.</div>"
            )
            self.chat_history.moveCursor(QtGui.QTextCursor.End)
        self._reset_ui_state()

    def _reset_ui_state(self):
        self.send_btn.setEnabled(True)
        self.input_box.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.input_box.setFocus()
        
        # Hide progress bar and update status label
        self.progress_bar.setVisible(False)
        self._update_status_label(is_thinking=False)
