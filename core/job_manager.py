"""
Job Manager for ComfyUI

Manages a queue of ComfyUI jobs with support for:
- Job queuing and prioritization
- Job status tracking
- Cancellation and retry
- Persistent job history
"""

import json
import os
import threading
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Callable, Any
from queue import Queue, PriorityQueue


class JobStatus(Enum):
    """Status of a job in the queue"""
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"


class JobPriority(Enum):
    """Priority levels for jobs"""
    LOW = 3
    NORMAL = 2
    HIGH = 1
    URGENT = 0


@dataclass
class Job:
    """Represents a single ComfyUI job"""
    id: str
    workflow_name: str
    node_name: str
    frames: List[int]
    status: JobStatus = JobStatus.PENDING
    priority: JobPriority = JobPriority.NORMAL
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    progress: float = 0.0
    current_frame: Optional[int] = None
    error_message: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    prompt_id: Optional[str] = None
    output_files: List[str] = field(default_factory=list)
    parameters: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert job to dictionary for serialization"""
        data = asdict(self)
        data['status'] = self.status.value
        data['priority'] = self.priority.value
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'Job':
        """Create job from dictionary"""
        data['status'] = JobStatus(data['status'])
        data['priority'] = JobPriority(data['priority'])
        return cls(**data)

    def __lt__(self, other):
        """Comparison for priority queue"""
        if self.priority.value != other.priority.value:
            return self.priority.value < other.priority.value
        return self.created_at < other.created_at


class JobManager:
    """Manages ComfyUI job queue and execution"""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        """Singleton pattern"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True

        self.jobs: Dict[str, Job] = {}
        self.job_queue: PriorityQueue = PriorityQueue()
        self.history: List[Job] = []
        self.max_history = 100

        self._processing = False
        self._processing_thread: Optional[threading.Thread] = None
        self._current_job: Optional[Job] = None
        self._stop_requested = False
        self._pause_requested = False

        # Callbacks
        self._on_job_start: Optional[Callable[[Job], None]] = None
        self._on_job_progress: Optional[Callable[[Job, float, str], None]] = None
        self._on_job_complete: Optional[Callable[[Job], None]] = None
        self._on_job_error: Optional[Callable[[Job, str], None]] = None
        self._on_queue_change: Optional[Callable[[], None]] = None

        # Executor function (set by process node)
        self._executor: Optional[Callable[[Job], bool]] = None

        # Load persisted jobs
        self._load_jobs()

    def _get_jobs_file_path(self) -> Optional[str]:
        """Get path to the jobs persistence file"""
        try:
            import nuke
            script_name = nuke.root().name()
            if not script_name or script_name == 'Root':
                return None
            script_dir = os.path.dirname(script_name)
            comfy_dir = os.path.join(script_dir, 'comfyui')
            os.makedirs(comfy_dir, exist_ok=True)
            return os.path.join(comfy_dir, 'jobs.json')
        except Exception:
            return None

    def _load_jobs(self):
        """Load persisted jobs from file"""
        jobs_file = self._get_jobs_file_path()
        if not jobs_file or not os.path.exists(jobs_file):
            return

        try:
            with open(jobs_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            for job_data in data.get('pending_jobs', []):
                job = Job.from_dict(job_data)
                if job.status in (JobStatus.PENDING, JobStatus.QUEUED, JobStatus.PAUSED):
                    self.jobs[job.id] = job
                    if job.status != JobStatus.PAUSED:
                        self.job_queue.put(job)

            for job_data in data.get('history', []):
                self.history.append(Job.from_dict(job_data))

        except Exception as e:
            print(f"[ComfyUI] Error loading jobs: {e}")

    def _save_jobs(self):
        """Save jobs to persistence file"""
        jobs_file = self._get_jobs_file_path()
        if not jobs_file:
            return

        try:
            pending_jobs = [
                job.to_dict() for job in self.jobs.values()
                if job.status in (JobStatus.PENDING, JobStatus.QUEUED, JobStatus.PAUSED)
            ]
            history = [job.to_dict() for job in self.history[-self.max_history:]]

            with open(jobs_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'pending_jobs': pending_jobs,
                    'history': history
                }, f, indent=2)

        except Exception as e:
            print(f"[ComfyUI] Error saving jobs: {e}")

    def _generate_job_id(self) -> str:
        """Generate unique job ID"""
        return f"job_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(self.jobs)}"

    def set_executor(self, executor: Callable[[Job], bool]):
        """Set the function that executes jobs"""
        self._executor = executor

    def set_callbacks(self,
                     on_start: Optional[Callable[[Job], None]] = None,
                     on_progress: Optional[Callable[[Job, float, str], None]] = None,
                     on_complete: Optional[Callable[[Job], None]] = None,
                     on_error: Optional[Callable[[Job, str], None]] = None,
                     on_queue_change: Optional[Callable[[], None]] = None):
        """Set callback functions for job events"""
        self._on_job_start = on_start
        self._on_job_progress = on_progress
        self._on_job_complete = on_complete
        self._on_job_error = on_error
        self._on_queue_change = on_queue_change

    def add_job(self,
                workflow_name: str,
                node_name: str,
                frames: List[int],
                priority: JobPriority = JobPriority.NORMAL,
                parameters: Optional[Dict[str, Any]] = None) -> Job:
        """Add a new job to the queue"""
        job = Job(
            id=self._generate_job_id(),
            workflow_name=workflow_name,
            node_name=node_name,
            frames=frames,
            priority=priority,
            parameters=parameters or {}
        )

        self.jobs[job.id] = job
        self.job_queue.put(job)
        job.status = JobStatus.QUEUED

        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()

        return job

    def remove_job(self, job_id: str) -> bool:
        """Remove a job from the queue"""
        if job_id not in self.jobs:
            return False

        job = self.jobs[job_id]
        if job.status == JobStatus.RUNNING:
            return False  # Can't remove running job

        job.status = JobStatus.CANCELLED
        self.history.append(job)
        del self.jobs[job_id]

        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()

        return True

    def cancel_job(self, job_id: str) -> bool:
        """Cancel a job (can cancel running job)"""
        if job_id not in self.jobs:
            return False

        job = self.jobs[job_id]
        if job.status == JobStatus.RUNNING:
            self._stop_requested = True

        job.status = JobStatus.CANCELLED
        job.completed_at = datetime.now().isoformat()
        self.history.append(job)
        del self.jobs[job_id]

        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()

        return True

    def pause_job(self, job_id: str) -> bool:
        """Pause a pending job"""
        if job_id not in self.jobs:
            return False

        job = self.jobs[job_id]
        if job.status not in (JobStatus.PENDING, JobStatus.QUEUED):
            return False

        job.status = JobStatus.PAUSED
        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()

        return True

    def resume_job(self, job_id: str) -> bool:
        """Resume a paused job"""
        if job_id not in self.jobs:
            return False

        job = self.jobs[job_id]
        if job.status != JobStatus.PAUSED:
            return False

        job.status = JobStatus.QUEUED
        self.job_queue.put(job)
        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()

        return True

    def retry_job(self, job_id: str) -> bool:
        """Retry a failed job"""
        if job_id not in self.jobs:
            # Check history
            for job in self.history:
                if job.id == job_id and job.status == JobStatus.FAILED:
                    # Re-add to queue
                    job.status = JobStatus.QUEUED
                    job.retry_count += 1
                    job.error_message = None
                    job.progress = 0.0
                    self.jobs[job.id] = job
                    self.job_queue.put(job)
                    self.history.remove(job)
                    self._save_jobs()
                    if self._on_queue_change:
                        self._on_queue_change()
                    return True
            return False

        job = self.jobs[job_id]
        if job.status != JobStatus.FAILED:
            return False

        job.status = JobStatus.QUEUED
        job.retry_count += 1
        job.error_message = None
        job.progress = 0.0
        self.job_queue.put(job)

        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()

        return True

    def change_priority(self, job_id: str, priority: JobPriority) -> bool:
        """Change job priority"""
        if job_id not in self.jobs:
            return False

        job = self.jobs[job_id]
        if job.status == JobStatus.RUNNING:
            return False

        job.priority = priority
        # Re-queue to update priority (simple approach)
        if job.status == JobStatus.QUEUED:
            # Note: PriorityQueue doesn't support re-ordering easily
            # The job will be processed based on new priority when dequeued
            pass

        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()

        return True

    def move_job_up(self, job_id: str) -> bool:
        """Move job up in priority (increase priority)"""
        if job_id not in self.jobs:
            return False

        job = self.jobs[job_id]
        if job.priority == JobPriority.URGENT:
            return False

        new_priority = JobPriority(job.priority.value - 1)
        return self.change_priority(job_id, new_priority)

    def move_job_down(self, job_id: str) -> bool:
        """Move job down in priority (decrease priority)"""
        if job_id not in self.jobs:
            return False

        job = self.jobs[job_id]
        if job.priority == JobPriority.LOW:
            return False

        new_priority = JobPriority(job.priority.value + 1)
        return self.change_priority(job_id, new_priority)

    def get_job(self, job_id: str) -> Optional[Job]:
        """Get job by ID"""
        return self.jobs.get(job_id)

    def get_pending_jobs(self) -> List[Job]:
        """Get all pending/queued jobs"""
        return [
            job for job in self.jobs.values()
            if job.status in (JobStatus.PENDING, JobStatus.QUEUED, JobStatus.PAUSED)
        ]

    def get_running_job(self) -> Optional[Job]:
        """Get currently running job"""
        return self._current_job

    def get_history(self, limit: int = 50) -> List[Job]:
        """Get job history"""
        return self.history[-limit:]

    def get_queue_stats(self) -> dict:
        """Get queue statistics"""
        pending = sum(1 for j in self.jobs.values() if j.status in (JobStatus.PENDING, JobStatus.QUEUED))
        paused = sum(1 for j in self.jobs.values() if j.status == JobStatus.PAUSED)
        completed = sum(1 for j in self.history if j.status == JobStatus.COMPLETED)
        failed = sum(1 for j in self.history if j.status == JobStatus.FAILED)

        return {
            'pending': pending,
            'paused': paused,
            'running': 1 if self._current_job else 0,
            'completed': completed,
            'failed': failed,
            'total_in_queue': len(self.jobs),
            'total_history': len(self.history)
        }

    def start_processing(self):
        """Start processing the job queue"""
        if self._processing:
            return

        if not self._executor:
            print("[ComfyUI] No executor set for job manager")
            return

        self._processing = True
        self._stop_requested = False
        self._processing_thread = threading.Thread(
            target=self._process_queue,
            daemon=True
        )
        self._processing_thread.start()

    def stop_processing(self):
        """Stop processing the job queue"""
        self._stop_requested = True
        self._processing = False

    def pause_processing(self):
        """Pause queue processing"""
        self._pause_requested = True

    def resume_processing(self):
        """Resume queue processing"""
        self._pause_requested = False

    def is_processing(self) -> bool:
        """Check if queue is being processed"""
        return self._processing

    def _process_queue(self):
        """Main queue processing loop"""
        while self._processing and not self._stop_requested:
            # Check for pause
            while self._pause_requested:
                time.sleep(0.5)
                if self._stop_requested:
                    break

            if self._stop_requested:
                break

            # Get next job
            try:
                if self.job_queue.empty():
                    time.sleep(0.5)
                    continue

                job = self.job_queue.get_nowait()

                # Skip if job was cancelled or paused
                if job.id not in self.jobs:
                    continue
                if job.status == JobStatus.PAUSED:
                    continue

                self._current_job = job
                job.status = JobStatus.RUNNING
                job.started_at = datetime.now().isoformat()

                if self._on_job_start:
                    self._on_job_start(job)

                # Execute job
                try:
                    success = self._executor(job)

                    if self._stop_requested:
                        job.status = JobStatus.CANCELLED
                        job.completed_at = datetime.now().isoformat()
                    elif success:
                        job.status = JobStatus.COMPLETED
                        job.progress = 100.0
                        job.completed_at = datetime.now().isoformat()
                        if self._on_job_complete:
                            self._on_job_complete(job)
                    else:
                        raise Exception("Job execution returned False")

                except Exception as e:
                    job.error_message = str(e)

                    if job.retry_count < job.max_retries:
                        # Retry
                        job.retry_count += 1
                        job.status = JobStatus.QUEUED
                        self.job_queue.put(job)
                        print(f"[ComfyUI] Job {job.id} failed, retrying ({job.retry_count}/{job.max_retries})")
                    else:
                        job.status = JobStatus.FAILED
                        job.completed_at = datetime.now().isoformat()
                        if self._on_job_error:
                            self._on_job_error(job, str(e))

                # Move completed/failed jobs to history
                if job.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
                    self.history.append(job)
                    if job.id in self.jobs:
                        del self.jobs[job.id]
                    # Trim history
                    if len(self.history) > self.max_history:
                        self.history = self.history[-self.max_history:]

                self._current_job = None
                self._save_jobs()

                if self._on_queue_change:
                    self._on_queue_change()

            except Exception as e:
                print(f"[ComfyUI] Error in job queue processing: {e}")
                time.sleep(1)

        self._processing = False
        self._current_job = None

    def update_job_progress(self, job_id: str, progress: float, message: str = ""):
        """Update job progress (called by executor)"""
        if job_id in self.jobs:
            job = self.jobs[job_id]
            job.progress = progress
            if self._on_job_progress:
                self._on_job_progress(job, progress, message)

    def set_job_current_frame(self, job_id: str, frame: int):
        """Set current frame being processed"""
        if job_id in self.jobs:
            self.jobs[job_id].current_frame = frame

    def add_job_output(self, job_id: str, output_path: str):
        """Add output file to job"""
        if job_id in self.jobs:
            self.jobs[job_id].output_files.append(output_path)

    def clear_history(self):
        """Clear job history"""
        self.history.clear()
        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()

    def clear_failed_jobs(self):
        """Clear failed jobs from history"""
        self.history = [j for j in self.history if j.status != JobStatus.FAILED]
        self._save_jobs()
        if self._on_queue_change:
            self._on_queue_change()


# Global instance accessor
def get_job_manager() -> JobManager:
    """Get the singleton JobManager instance"""
    return JobManager()
