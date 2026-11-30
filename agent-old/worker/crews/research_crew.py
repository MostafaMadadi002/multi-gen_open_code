"""Research crew: Manager → Researcher → Reviewer."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from crewai import Agent, Crew, Process, Task

from worker.config import load_yaml_config, role_settings
from worker.llm_pool import GeminiKeyPool, llm_for_roles, role_assignments
from worker.tools.file_tools import make_file_tools

if TYPE_CHECKING:
    from worker.trace import RunTracer


def build_research_crew(
    goal: str,
    run_dir: Path,
    pool: GeminiKeyPool | None = None,
    tracer: RunTracer | None = None,
) -> Crew:
    pool = pool or GeminiKeyPool()
    roles = ["project_manager", "researcher", "reviewer"]
    llms = llm_for_roles(roles, pool=pool)
    if tracer is not None:
        tracer.role_models = {
            "Research Lead": role_settings("project_manager")["model"],
            "Researcher": role_settings("researcher")["model"],
            "Research Editor": role_settings("reviewer")["model"],
        }
        for row in role_assignments(roles, pool):
            tracer.log(
                "assignment",
                agent=row["role"],
                model=row["model"],
                detail=f"tier={row['tier']} key={row['key_mask']} — {row.get('note') or ''}",
            )

    file_tools = make_file_tools(run_dir)
    cfg = load_yaml_config()
    step_cb = tracer.step_callback if tracer else None
    task_cb = tracer.task_callback if tracer else None

    manager = Agent(
        role="Research Lead",
        goal="Frame research questions and decide what a useful brief must answer.",
        backstory=(
            "You scope research tightly so the output is actionable for a "
            "developer/freelancer, not a vague essay."
        ),
        llm=llms["project_manager"],
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    researcher = Agent(
        role="Researcher",
        goal="Produce a structured research brief with trade-offs and recommendations.",
        backstory=(
            "You synthesize technical and market knowledge clearly. "
            "You save RESEARCH.md and NOTES.md into the workspace."
        ),
        llm=llms["researcher"],
        tools=file_tools,
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    reviewer = Agent(
        role="Research Editor",
        goal="Tighten the brief, flag weak claims, and produce a final executive summary.",
        backstory=(
            "You edit for clarity and honesty about uncertainty. "
            "You write SUMMARY.md into the workspace."
        ),
        llm=llms["reviewer"],
        tools=file_tools,
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    scope_task = Task(
        description=(
            f"Research topic:\n{goal}\n\n"
            "List 3–6 concrete questions to answer and the intended audience "
            "(developer / freelancer / product)."
        ),
        expected_output="Scoped research questions and audience.",
        agent=manager,
    )

    research_task = Task(
        description=(
            f"Topic:\n{goal}\n\n"
            "Answer the scoped questions. Cover options, trade-offs, risks, and "
            "a clear recommendation. Write RESEARCH.md (main brief) and NOTES.md "
            "(bullet notes) with write_workspace_file."
        ),
        expected_output="Paths written and a short outline of findings.",
        agent=researcher,
        context=[scope_task],
    )

    edit_task = Task(
        description=(
            "Edit the research for clarity. Add SUMMARY.md with a 10-line executive "
            "summary and next actions. Use write_workspace_file."
        ),
        expected_output="Final summary confirmation.",
        agent=reviewer,
        context=[scope_task, research_task],
    )

    return Crew(
        agents=[manager, researcher, reviewer],
        tasks=[scope_task, research_task, edit_task],
        process=Process.sequential,
        verbose=True,
        tracing=False,
        max_rpm=cfg.get("max_rpm", 8),
        task_callback=task_cb,
        step_callback=step_cb,
    )
