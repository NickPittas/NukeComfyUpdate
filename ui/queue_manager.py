"""
Queue Manager UI for ComfyUI

Provides a PySide6 dialog for managing the ComfyUI job queue with:
- Job list with status and progress
- Add/remove/cancel jobs
- Priority management
- History view
"""

try:
    from PySide6.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget,
        QTableWidget, QTableWidgetItem, QPushButton, QProgressBar,
        QLabel, QHeaderView, QAbstractItemView, QMessageBox,
        QGroupBox, QSplitter, QTextEdit, QComboBox, QSpinBox,
        QCheckBox
    )
    from PySide6.QtCore import Qt, QTimer, Signal, QObject
    from PySide6.QtGui import QColor, QBrush, QFont
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

import nuke
from typing import Optional, List
from NukeComfy.core.job_manager import (
    JobManager, Job, JobStatus, JobPriority, get_job_manager
)


class QueueUpdateSignals(QObject):
    """Signals for thread-safe UI updates"""
    queue_changed = Signal()
    job_progress = Signal(str, float, str)  # job_id, progress, message


class QueueManagerDialog(QDialog):
    """Main queue manager dialog"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ComfyUI Job Queue Manager")
        self.setMinimumSize(800, 600)

        self.job_manager = get_job_manager()
        self.signals = QueueUpdateSignals()

        # Connect signals
        self.signals.queue_changed.connect(self._refresh_ui)
        self.signals.job_progress.connect(self._update_job_progress)

        # Set up callbacks
        self.job_manager.set_callbacks(
            on_queue_change=self._on_queue_change,
            on_progress=self._on_job_progress
        )

        self._setup_ui()
        self._refresh_ui()

        # Auto-refresh timer
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._refresh_ui)
        self.refresh_timer.start(2000)  # Refresh every 2 seconds

    def _setup_ui(self):
        """Set up the dialog UI"""
        layout = QVBoxLayout(self)

        # Stats bar
        stats_layout = QHBoxLayout()
        self.stats_label = QLabel("Queue: 0 pending | 0 running | 0 completed")
        stats_layout.addWidget(self.stats_label)
        stats_layout.addStretch()

        # Processing controls
        self.start_btn = QPushButton("Start Processing")
        self.start_btn.clicked.connect(self._start_processing)
        stats_layout.addWidget(self.start_btn)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.clicked.connect(self._stop_processing)
        self.stop_btn.setEnabled(False)
        stats_layout.addWidget(self.stop_btn)

        layout.addLayout(stats_layout)

        # Tab widget
        tabs = QTabWidget()
        layout.addWidget(tabs)

        # Queue tab
        queue_widget = self._create_queue_tab()
        tabs.addTab(queue_widget, "Queue")

        # History tab
        history_widget = self._create_history_tab()
        tabs.addTab(history_widget, "History")

        # Details panel
        details_group = QGroupBox("Job Details")
        details_layout = QVBoxLayout(details_group)
        self.details_text = QTextEdit()
        self.details_text.setReadOnly(True)
        self.details_text.setMaximumHeight(150)
        details_layout.addWidget(self.details_text)
        layout.addWidget(details_group)

        # Bottom buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self._refresh_ui)
        button_layout.addWidget(refresh_btn)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        button_layout.addWidget(close_btn)

        layout.addLayout(button_layout)

    def _create_queue_tab(self) -> QWidget:
        """Create the queue tab"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Queue table
        self.queue_table = QTableWidget()
        self.queue_table.setColumnCount(7)
        self.queue_table.setHorizontalHeaderLabels([
            "ID", "Workflow", "Node", "Frames", "Status", "Progress", "Priority"
        ])
        self.queue_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.queue_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.queue_table.itemSelectionChanged.connect(self._on_queue_selection_changed)

        header = self.queue_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeToContents)

        layout.addWidget(self.queue_table)

        # Queue action buttons
        actions_layout = QHBoxLayout()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel_selected)
        self.cancel_btn.setEnabled(False)
        actions_layout.addWidget(self.cancel_btn)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.clicked.connect(self._pause_selected)
        self.pause_btn.setEnabled(False)
        actions_layout.addWidget(self.pause_btn)

        self.resume_btn = QPushButton("Resume")
        self.resume_btn.clicked.connect(self._resume_selected)
        self.resume_btn.setEnabled(False)
        actions_layout.addWidget(self.resume_btn)

        actions_layout.addStretch()

        self.priority_up_btn = QPushButton("Priority +")
        self.priority_up_btn.clicked.connect(self._increase_priority)
        self.priority_up_btn.setEnabled(False)
        actions_layout.addWidget(self.priority_up_btn)

        self.priority_down_btn = QPushButton("Priority -")
        self.priority_down_btn.clicked.connect(self._decrease_priority)
        self.priority_down_btn.setEnabled(False)
        actions_layout.addWidget(self.priority_down_btn)

        layout.addLayout(actions_layout)

        return widget

    def _create_history_tab(self) -> QWidget:
        """Create the history tab"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # History table
        self.history_table = QTableWidget()
        self.history_table.setColumnCount(6)
        self.history_table.setHorizontalHeaderLabels([
            "ID", "Workflow", "Status", "Started", "Completed", "Duration"
        ])
        self.history_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.history_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.history_table.itemSelectionChanged.connect(self._on_history_selection_changed)

        header = self.history_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)

        layout.addWidget(self.history_table)

        # History action buttons
        actions_layout = QHBoxLayout()

        self.retry_btn = QPushButton("Retry Failed")
        self.retry_btn.clicked.connect(self._retry_selected)
        self.retry_btn.setEnabled(False)
        actions_layout.addWidget(self.retry_btn)

        actions_layout.addStretch()

        clear_failed_btn = QPushButton("Clear Failed")
        clear_failed_btn.clicked.connect(self._clear_failed)
        actions_layout.addWidget(clear_failed_btn)

        clear_all_btn = QPushButton("Clear All History")
        clear_all_btn.clicked.connect(self._clear_history)
        actions_layout.addWidget(clear_all_btn)

        layout.addLayout(actions_layout)

        return widget

    def _on_queue_change(self):
        """Callback when queue changes (from job manager thread)"""
        self.signals.queue_changed.emit()

    def _on_job_progress(self, job: Job, progress: float, message: str):
        """Callback when job progress updates (from job manager thread)"""
        self.signals.job_progress.emit(job.id, progress, message)

    def _refresh_ui(self):
        """Refresh all UI elements"""
        self._update_stats()
        self._update_queue_table()
        self._update_history_table()
        self._update_button_states()

    def _update_stats(self):
        """Update stats label"""
        stats = self.job_manager.get_queue_stats()
        self.stats_label.setText(
            f"Queue: {stats['pending']} pending | "
            f"{stats['running']} running | "
            f"{stats['paused']} paused | "
            f"History: {stats['completed']} completed | "
            f"{stats['failed']} failed"
        )

    def _update_queue_table(self):
        """Update the queue table"""
        jobs = self.job_manager.get_pending_jobs()
        running = self.job_manager.get_running_job()
        if running:
            jobs = [running] + [j for j in jobs if j.id != running.id]

        self.queue_table.setRowCount(len(jobs))

        for row, job in enumerate(jobs):
            self.queue_table.setItem(row, 0, QTableWidgetItem(job.id))
            self.queue_table.setItem(row, 1, QTableWidgetItem(job.workflow_name))
            self.queue_table.setItem(row, 2, QTableWidgetItem(job.node_name))

            frames_str = f"{job.frames[0]}-{job.frames[-1]}" if len(job.frames) > 1 else str(job.frames[0])
            self.queue_table.setItem(row, 3, QTableWidgetItem(frames_str))

            status_item = QTableWidgetItem(job.status.value.upper())
            status_item.setForeground(self._get_status_color(job.status))
            self.queue_table.setItem(row, 4, status_item)

            progress_item = QTableWidgetItem(f"{job.progress:.1f}%")
            self.queue_table.setItem(row, 5, progress_item)

            priority_item = QTableWidgetItem(job.priority.name)
            self.queue_table.setItem(row, 6, priority_item)

    def _update_history_table(self):
        """Update the history table"""
        history = self.job_manager.get_history(50)
        history.reverse()  # Most recent first

        self.history_table.setRowCount(len(history))

        for row, job in enumerate(history):
            self.history_table.setItem(row, 0, QTableWidgetItem(job.id))
            self.history_table.setItem(row, 1, QTableWidgetItem(job.workflow_name))

            status_item = QTableWidgetItem(job.status.value.upper())
            status_item.setForeground(self._get_status_color(job.status))
            self.history_table.setItem(row, 2, status_item)

            started = job.started_at.split('T')[1][:8] if job.started_at else "-"
            self.history_table.setItem(row, 3, QTableWidgetItem(started))

            completed = job.completed_at.split('T')[1][:8] if job.completed_at else "-"
            self.history_table.setItem(row, 4, QTableWidgetItem(completed))

            duration = self._calculate_duration(job.started_at, job.completed_at)
            self.history_table.setItem(row, 5, QTableWidgetItem(duration))

    def _update_job_progress(self, job_id: str, progress: float, message: str):
        """Update progress for a specific job"""
        for row in range(self.queue_table.rowCount()):
            item = self.queue_table.item(row, 0)
            if item and item.text() == job_id:
                self.queue_table.item(row, 5).setText(f"{progress:.1f}%")
                break

    def _update_button_states(self):
        """Update button enabled states"""
        processing = self.job_manager.is_processing()
        self.start_btn.setEnabled(not processing)
        self.stop_btn.setEnabled(processing)

        queue_selected = len(self.queue_table.selectedItems()) > 0
        self.cancel_btn.setEnabled(queue_selected)
        self.pause_btn.setEnabled(queue_selected)
        self.resume_btn.setEnabled(queue_selected)
        self.priority_up_btn.setEnabled(queue_selected)
        self.priority_down_btn.setEnabled(queue_selected)

        history_selected = len(self.history_table.selectedItems()) > 0
        self.retry_btn.setEnabled(history_selected)

    def _get_status_color(self, status: JobStatus) -> QBrush:
        """Get color for job status"""
        colors = {
            JobStatus.PENDING: QColor(150, 150, 150),
            JobStatus.QUEUED: QColor(100, 100, 200),
            JobStatus.RUNNING: QColor(50, 150, 50),
            JobStatus.COMPLETED: QColor(0, 200, 0),
            JobStatus.FAILED: QColor(200, 50, 50),
            JobStatus.CANCELLED: QColor(150, 100, 50),
            JobStatus.PAUSED: QColor(200, 200, 0),
        }
        return QBrush(colors.get(status, QColor(100, 100, 100)))

    def _calculate_duration(self, started: Optional[str], completed: Optional[str]) -> str:
        """Calculate duration string"""
        if not started or not completed:
            return "-"
        try:
            from datetime import datetime
            start = datetime.fromisoformat(started)
            end = datetime.fromisoformat(completed)
            delta = end - start
            seconds = int(delta.total_seconds())
            if seconds < 60:
                return f"{seconds}s"
            elif seconds < 3600:
                return f"{seconds // 60}m {seconds % 60}s"
            else:
                return f"{seconds // 3600}h {(seconds % 3600) // 60}m"
        except Exception:
            return "-"

    def _get_selected_queue_job_id(self) -> Optional[str]:
        """Get selected job ID from queue table"""
        items = self.queue_table.selectedItems()
        if items:
            row = items[0].row()
            return self.queue_table.item(row, 0).text()
        return None

    def _get_selected_history_job_id(self) -> Optional[str]:
        """Get selected job ID from history table"""
        items = self.history_table.selectedItems()
        if items:
            row = items[0].row()
            return self.history_table.item(row, 0).text()
        return None

    def _on_queue_selection_changed(self):
        """Handle queue selection change"""
        self._update_button_states()
        job_id = self._get_selected_queue_job_id()
        if job_id:
            job = self.job_manager.get_job(job_id)
            if job:
                self._show_job_details(job)

    def _on_history_selection_changed(self):
        """Handle history selection change"""
        self._update_button_states()
        job_id = self._get_selected_history_job_id()
        if job_id:
            for job in self.job_manager.get_history():
                if job.id == job_id:
                    self._show_job_details(job)
                    break

    def _show_job_details(self, job: Job):
        """Show job details in details panel"""
        details = f"Job ID: {job.id}\n"
        details += f"Workflow: {job.workflow_name}\n"
        details += f"Node: {job.node_name}\n"
        details += f"Frames: {job.frames}\n"
        details += f"Status: {job.status.value}\n"
        details += f"Priority: {job.priority.name}\n"
        details += f"Progress: {job.progress:.1f}%\n"
        details += f"Created: {job.created_at}\n"

        if job.started_at:
            details += f"Started: {job.started_at}\n"
        if job.completed_at:
            details += f"Completed: {job.completed_at}\n"
        if job.error_message:
            details += f"Error: {job.error_message}\n"
        if job.output_files:
            details += f"Outputs: {len(job.output_files)} files\n"

        self.details_text.setText(details)

    # Action handlers
    def _start_processing(self):
        """Start queue processing"""
        self.job_manager.start_processing()
        self._update_button_states()

    def _stop_processing(self):
        """Stop queue processing"""
        self.job_manager.stop_processing()
        self._update_button_states()

    def _cancel_selected(self):
        """Cancel selected job"""
        job_id = self._get_selected_queue_job_id()
        if job_id:
            self.job_manager.cancel_job(job_id)

    def _pause_selected(self):
        """Pause selected job"""
        job_id = self._get_selected_queue_job_id()
        if job_id:
            self.job_manager.pause_job(job_id)

    def _resume_selected(self):
        """Resume selected job"""
        job_id = self._get_selected_queue_job_id()
        if job_id:
            self.job_manager.resume_job(job_id)

    def _increase_priority(self):
        """Increase priority of selected job"""
        job_id = self._get_selected_queue_job_id()
        if job_id:
            self.job_manager.move_job_up(job_id)

    def _decrease_priority(self):
        """Decrease priority of selected job"""
        job_id = self._get_selected_queue_job_id()
        if job_id:
            self.job_manager.move_job_down(job_id)

    def _retry_selected(self):
        """Retry selected failed job"""
        job_id = self._get_selected_history_job_id()
        if job_id:
            self.job_manager.retry_job(job_id)

    def _clear_failed(self):
        """Clear failed jobs from history"""
        reply = QMessageBox.question(
            self, "Clear Failed Jobs",
            "Remove all failed jobs from history?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.job_manager.clear_failed_jobs()

    def _clear_history(self):
        """Clear all history"""
        reply = QMessageBox.question(
            self, "Clear History",
            "Remove all jobs from history?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.job_manager.clear_history()

    def closeEvent(self, event):
        """Handle dialog close"""
        self.refresh_timer.stop()
        super().closeEvent(event)


def show_queue_manager():
    """Show the queue manager dialog"""
    if not PYSIDE_AVAILABLE:
        nuke.message("PySide6 is required for the Queue Manager UI")
        return

    try:
        dialog = QueueManagerDialog()
        dialog.exec_()
    except Exception as e:
        nuke.message(f"Error opening Queue Manager: {e}")
