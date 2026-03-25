from fixflow.domain.models import PatchTask, TaskState


class WorkflowError(ValueError):
    """Raised when a task transition is not allowed."""


ALLOWED_TRANSITIONS: dict[TaskState, set[TaskState]] = {
    TaskState.TRIAGE: {TaskState.PLANNED, TaskState.FAILED},
    TaskState.PLANNED: {TaskState.WAITING_FOR_APPROVAL, TaskState.FAILED},
    TaskState.WAITING_FOR_APPROVAL: {TaskState.APPROVED, TaskState.REJECTED, TaskState.FAILED},
    TaskState.APPROVED: {TaskState.EXECUTING, TaskState.FAILED},
    TaskState.REJECTED: {TaskState.WAITING_FOR_APPROVAL},
    TaskState.EXECUTING: {TaskState.VALIDATED, TaskState.FAILED},
    TaskState.VALIDATED: {TaskState.PR_READY, TaskState.FAILED},
    TaskState.PR_READY: {TaskState.COMPLETED, TaskState.FAILED},
    TaskState.COMPLETED: set(),
    TaskState.FAILED: set(),
}


def transition(task: PatchTask, new_state: TaskState) -> PatchTask:
    allowed = ALLOWED_TRANSITIONS[task.state]
    if new_state not in allowed:
        raise WorkflowError(f"Cannot transition task from {task.state.value} to {new_state.value}.")
    task.state = new_state
    task.touch()
    return task

