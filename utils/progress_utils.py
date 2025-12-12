"""
Progress Management Utilities

Handles progress tracking and user feedback for ComfyUI operations including:
- Progress bar management
- Status updates
- Background task monitoring
- User cancellation handling
"""

import nuke
import nukescripts
import threading
import time
from typing import Callable, Optional, Any
from queue import Queue, Empty


class ProgressManager:
    """Manages progress tracking for long-running operations"""
    
    def __init__(self):
        """Initialize progress manager"""
        self.progress_queue = Queue()
        self.cancel_event = threading.Event()
        self.current_task = None
        self.progress_dialog = None
        
    def start_progress(self, title: str = "Processing", 
                      message: str = "Please wait...", 
                      cancellable: bool = True) -> bool:
        """
        Start progress tracking
        
        Args:
            title: Progress dialog title
            message: Initial message
            cancellable: Whether operation can be cancelled
            
        Returns:
            True if progress started successfully
        """
        try:
            if nuke.GUI:
                # Create progress task
                self.current_task = nuke.ProgressTask(title)
                self.current_task.setMessage(message)
                
                if cancellable:
                    self.cancel_event.clear()
                
                return True
            else:
                # Non-GUI mode - just print status
                print(f"{title}: {message}")
                return True
                
        except Exception as e:
            print(f"Error starting progress: {e}")
            return False
    
    def update_progress(self, progress: float, message: str = None) -> bool:
        """
        Update progress
        
        Args:
            progress: Progress value (0.0 to 1.0)
            message: Optional status message
            
        Returns:
            True if should continue, False if cancelled
        """
        try:
            if self.current_task:
                # Check for cancellation
                if self.current_task.isCancelled():
                    self.cancel_event.set()
                    return False
                
                # Update progress
                self.current_task.setProgress(int(progress * 100))
                
                if message:
                    self.current_task.setMessage(message)
                
                return True
            else:
                # Non-GUI mode
                if message:
                    print(f"Progress: {progress*100:.1f}% - {message}")
                else:
                    print(f"Progress: {progress*100:.1f}%")
                
                return not self.cancel_event.is_set()
                
        except Exception as e:
            print(f"Error updating progress: {e}")
            return False
    
    def finish_progress(self, success: bool = True, message: str = None):
        """
        Finish progress tracking
        
        Args:
            success: Whether operation completed successfully
            message: Final message
        """
        try:
            if self.current_task:
                if success:
                    self.current_task.setProgress(100)
                    if message:
                        self.current_task.setMessage(message)
                else:
                    if message:
                        self.current_task.setMessage(f"Error: {message}")
                
                # Clean up
                del self.current_task
                self.current_task = None
            else:
                # Non-GUI mode
                status = "Complete" if success else "Failed"
                if message:
                    print(f"{status}: {message}")
                else:
                    print(status)
                    
        except Exception as e:
            print(f"Error finishing progress: {e}")
    
    def is_cancelled(self) -> bool:
        """Check if operation was cancelled"""
        if self.current_task:
            return self.current_task.isCancelled()
        return self.cancel_event.is_set()
    
    def cancel(self):
        """Cancel current operation"""
        self.cancel_event.set()
        if self.current_task:
            # Note: Nuke's ProgressTask doesn't have a direct cancel method
            # Cancellation is handled through user interaction
            pass


class BackgroundTaskManager:
    """Manages background tasks with progress tracking"""
    
    def __init__(self):
        """Initialize background task manager"""
        self.active_tasks = {}
        self.task_counter = 0
        
    def start_task(self, target: Callable, args: tuple = (), 
                   kwargs: dict = None, title: str = "Background Task",
                   progress_callback: Callable = None) -> str:
        """
        Start a background task
        
        Args:
            target: Function to run in background
            args: Function arguments
            kwargs: Function keyword arguments
            title: Task title for progress tracking
            progress_callback: Optional progress callback function
            
        Returns:
            Task ID
        """
        if kwargs is None:
            kwargs = {}
        
        task_id = f"task_{self.task_counter}"
        self.task_counter += 1
        
        # Create progress manager for this task
        progress_manager = ProgressManager()
        
        # Wrapper function that handles progress
        def task_wrapper():
            try:
                progress_manager.start_progress(title)
                
                # Add progress manager to kwargs if target accepts it
                if 'progress_manager' in target.__code__.co_varnames:
                    kwargs['progress_manager'] = progress_manager
                
                # Run the target function
                result = target(*args, **kwargs)
                
                progress_manager.finish_progress(True, "Task completed")
                
                # Notify completion
                if progress_callback:
                    progress_callback(task_id, True, result)
                    
            except Exception as e:
                progress_manager.finish_progress(False, str(e))
                
                # Notify error
                if progress_callback:
                    progress_callback(task_id, False, str(e))
            finally:
                # Clean up
                if task_id in self.active_tasks:
                    del self.active_tasks[task_id]
        
        # Start thread
        thread = threading.Thread(target=task_wrapper, daemon=True)
        thread.start()
        
        # Store task info
        self.active_tasks[task_id] = {
            'thread': thread,
            'progress_manager': progress_manager,
            'title': title
        }
        
        return task_id
    
    def cancel_task(self, task_id: str) -> bool:
        """
        Cancel a background task
        
        Args:
            task_id: Task ID to cancel
            
        Returns:
            True if task was cancelled
        """
        if task_id in self.active_tasks:
            task_info = self.active_tasks[task_id]
            progress_manager = task_info['progress_manager']
            progress_manager.cancel()
            return True
        return False
    
    def get_task_status(self, task_id: str) -> dict:
        """
        Get status of a background task
        
        Args:
            task_id: Task ID
            
        Returns:
            Dictionary with task status
        """
        if task_id in self.active_tasks:
            task_info = self.active_tasks[task_id]
            thread = task_info['thread']
            progress_manager = task_info['progress_manager']
            
            return {
                'active': thread.is_alive(),
                'cancelled': progress_manager.is_cancelled(),
                'title': task_info['title']
            }
        else:
            return {
                'active': False,
                'cancelled': False,
                'title': 'Unknown'
            }
    
    def cancel_all_tasks(self):
        """Cancel all active background tasks"""
        for task_id in list(self.active_tasks.keys()):
            self.cancel_task(task_id)
    
    def wait_for_task(self, task_id: str, timeout: float = None) -> bool:
        """
        Wait for a task to complete
        
        Args:
            task_id: Task ID to wait for
            timeout: Maximum time to wait (None for no timeout)
            
        Returns:
            True if task completed, False if timeout
        """
        if task_id in self.active_tasks:
            thread = self.active_tasks[task_id]['thread']
            thread.join(timeout)
            return not thread.is_alive()
        return True  # Task not found, consider it completed


class ProgressCallback:
    """Helper class for creating progress callbacks"""
    
    def __init__(self, progress_manager: ProgressManager, 
                 total_steps: int = 100, step_offset: float = 0.0):
        """
        Initialize progress callback
        
        Args:
            progress_manager: Progress manager instance
            total_steps: Total number of steps
            step_offset: Starting progress offset (0.0 to 1.0)
        """
        self.progress_manager = progress_manager
        self.total_steps = total_steps
        self.step_offset = step_offset
        self.current_step = 0
        
    def update(self, step: int = None, message: str = None) -> bool:
        """
        Update progress
        
        Args:
            step: Current step (auto-increments if None)
            message: Status message
            
        Returns:
            True if should continue, False if cancelled
        """
        if step is not None:
            self.current_step = step
        else:
            self.current_step += 1
        
        # Calculate progress
        progress = self.step_offset + (self.current_step / self.total_steps) * (1.0 - self.step_offset)
        progress = min(1.0, max(0.0, progress))  # Clamp to 0-1
        
        return self.progress_manager.update_progress(progress, message)
    
    def finish(self, message: str = None):
        """Finish progress tracking"""
        self.progress_manager.finish_progress(True, message)


# Global instances for convenience
_global_progress_manager = ProgressManager()
_global_task_manager = BackgroundTaskManager()


def start_progress(title: str = "Processing", message: str = "Please wait...", 
                  cancellable: bool = True) -> bool:
    """Global function to start progress tracking"""
    return _global_progress_manager.start_progress(title, message, cancellable)


def update_progress(progress: float, message: str = None) -> bool:
    """Global function to update progress"""
    return _global_progress_manager.update_progress(progress, message)


def finish_progress(success: bool = True, message: str = None):
    """Global function to finish progress tracking"""
    _global_progress_manager.finish_progress(success, message)


def is_cancelled() -> bool:
    """Global function to check if operation was cancelled"""
    return _global_progress_manager.is_cancelled()


def start_background_task(target: Callable, args: tuple = (), kwargs: dict = None,
                         title: str = "Background Task", 
                         progress_callback: Callable = None) -> str:
    """Global function to start background task"""
    return _global_task_manager.start_task(target, args, kwargs, title, progress_callback)
