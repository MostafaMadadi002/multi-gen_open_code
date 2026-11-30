"""Coding / development crew: Manager → Developer → Reviewer."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from crewai import Agent, Crew, Process, Task

from worker.config import load_yaml_config, role_settings
from worker.llm_pool import GeminiKeyPool, llm_for_roles, role_assignments
from worker.tools.file_tools import make_file_tools
from worker.tools.shell_tools import make_shell_tools

if TYPE_CHECKING:
    from worker.trace import RunTracer


def build_coding_crew(
    goal: str,
    run_dir: Path,
    pool: GeminiKeyPool | None = None,
    tracer: RunTracer | None = None,
) -> Crew:
    pool = pool or GeminiKeyPool()
    roles = ["project_manager", "developer", "reviewer"]
    llms = llm_for_roles(roles, pool=pool)
    if tracer is not None:
        tracer.role_models = {
            "Project Manager": role_settings("project_manager")["model"],
            "Developer": role_settings("developer")["model"],
            "Code Reviewer": role_settings("reviewer")["model"],
        }
        for row in role_assignments(roles, pool):
            tracer.log(
                "assignment",
                agent=row["role"],
                model=row["model"],
                detail=f"tier={row['tier']} key={row['key_mask']} — {row.get('note') or ''}",
            )

    file_tools = make_file_tools(run_dir)
    shell_tools = make_shell_tools(run_dir)
    cfg = load_yaml_config()
    step_cb = tracer.step_callback if tracer else None
    task_cb = tracer.task_callback if tracer else None

    manager = Agent(
        role="Project Manager",
        goal="Break coding work into clear steps and keep scope tight for a solo builder.",
        backstory=(
            "You are a pragmatic tech lead. You clarify requirements, define "
            "file layout, and hand precise instructions to the developer."
        ),
        llm=llms["project_manager"],
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    developer = Agent(
        role="Developer",
        goal="Implement working code and save every deliverable into the workspace.",
        backstory=(
            "You are a full-stack engineer who writes clean, runnable code. "
            "You always use write_workspace_file to persist source files."
        ),
        llm=llms["developer"],
        tools=file_tools + shell_tools,
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    reviewer = Agent(
        role="Code Reviewer",
        goal="Check quality, list risks, and summarize how to run the result.",
        backstory=(
            "You review for correctness, missing edge cases, and clarity. "
            "You write a final REVIEW.md into the workspace."
        ),
        llm=llms["reviewer"],
        tools=file_tools,
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    plan_task = Task(
        description=(
            f"User request:\n{goal}\n\n"
            "Create a short implementation plan: files to create, tech choices, "
            "and acceptance criteria. Keep it practical for a single session."
        ),
        expected_output="A concise markdown implementation plan.",
        agent=manager,
    )

    build_task = Task(
        description=(
            f"User request:\n{goal}\n\n"
            "Implement the plan. Write all source files with write_workspace_file. "
            "Prefer simple, runnable solutions. Include a brief README.md in the workspace."
        ),
        expected_output="Confirmation of files written and a short summary of what was built.",
        agent=developer,
        context=[plan_task],
    )

    review_task = Task(
        description=(
            "Review the workspace output. List issues (if any), how to run/test, "
            "and write REVIEW.md via write_workspace_file."
        ),
        expected_output="Final review notes and path to REVIEW.md.",
        agent=reviewer,
        context=[plan_task, build_task],
    )

    return Crew(
        agents=[manager, developer, reviewer],
        tasks=[plan_task, build_task, review_task],
        process=Process.sequential,
        verbose=True,
        tracing=False,
        max_rpm=cfg.get("max_rpm", 8),
        task_callback=task_cb,
        step_callback=step_cb,
    )
