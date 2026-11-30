"""Freelance / marketing crew: Manager → Marketing → Reviewer."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from crewai import Agent, Crew, Process, Task

from worker.config import load_yaml_config, role_settings
from worker.llm_pool import GeminiKeyPool, llm_for_roles, role_assignments
from worker.tools.file_tools import make_file_tools

if TYPE_CHECKING:
    from worker.trace import RunTracer


def build_freelance_crew(
    goal: str,
    run_dir: Path,
    pool: GeminiKeyPool | None = None,
    tracer: RunTracer | None = None,
) -> Crew:
    pool = pool or GeminiKeyPool()
    roles = ["project_manager", "marketing", "reviewer"]
    llms = llm_for_roles(roles, pool=pool)
    if tracer is not None:
        tracer.role_models = {
            "Freelance Account Manager": role_settings("project_manager")["model"],
            "Marketing & Proposal Writer": role_settings("marketing")["model"],
            "Client Comms Reviewer": role_settings("reviewer")["model"],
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
        role="Freelance Account Manager",
        goal="Clarify the client ask, positioning, and deliverables for proposals or portfolio.",
        backstory=(
            "You manage freelance pipeline work: proposals, bios, case studies. "
            "You never invent fake client results; you stay credible."
        ),
        llm=llms["project_manager"],
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    marketer = Agent(
        role="Marketing & Proposal Writer",
        goal="Write persuasive but honest freelance proposals, bios, and portfolio blurbs.",
        backstory=(
            "You write Upwork/Freelancer-style proposals and portfolio copy that "
            "sound human, specific, and professional. You save PROPOSAL.md, "
            "PORTFOLIO_BIO.md, and optionally SAMPLE_OUTLINE.md."
        ),
        llm=llms["marketing"],
        tools=file_tools,
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    reviewer = Agent(
        role="Client Comms Reviewer",
        goal="Polish tone, remove fluff, and ensure the copy is ready to paste.",
        backstory=(
            "You tighten freelance copy for clarity and conversion without hype. "
            "You write FINAL_COPY.md into the workspace."
        ),
        llm=llms["reviewer"],
        tools=file_tools,
        allow_delegation=False,
        verbose=True,
        step_callback=step_cb,
    )

    brief_task = Task(
        description=(
            f"Freelance / marketing request:\n{goal}\n\n"
            "Extract: target platform (if any), offer, proof points to emphasize, "
            "tone, and CTA. If info is missing, make reasonable assumptions and label them."
        ),
        expected_output="A short creative brief.",
        agent=manager,
    )

    write_task = Task(
        description=(
            f"Request:\n{goal}\n\n"
            "Based on the brief, produce:\n"
            "1) PROPOSAL.md — ready-to-send proposal or pitch\n"
            "2) PORTFOLIO_BIO.md — short bio / positioning\n"
            "3) SAMPLE_OUTLINE.md — optional sample/work outline if useful\n"
            "Use write_workspace_file for each. Do not claim fake metrics."
        ),
        expected_output="Confirmation of files written.",
        agent=marketer,
        context=[brief_task],
    )

    polish_task = Task(
        description=(
            "Review the drafts. Produce FINAL_COPY.md combining the best proposal "
            "and bio into paste-ready text. Flag anything that needs real numbers "
            "from the user. Use write_workspace_file."
        ),
        expected_output="Final paste-ready copy confirmation.",
        agent=reviewer,
        context=[brief_task, write_task],
    )

    return Crew(
        agents=[manager, marketer, reviewer],
        tasks=[brief_task, write_task, polish_task],
        process=Process.sequential,
        verbose=True,
        tracing=False,
        max_rpm=cfg.get("max_rpm", 8),
        task_callback=task_cb,
        step_callback=step_cb,
    )
