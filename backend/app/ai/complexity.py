from __future__ import annotations

import re
from typing import Any


def estimate_assignment_profile(title: str, description: str = "", task_type: str = "assignment") -> dict[str, Any]:
    """Estimate workload (minutes), difficulty (1-5), recommended priority, and subtasks.

    Uses academic engineering heuristics (supporting English & Persian keywords) so every
    newly imported LMS task immediately gets realistic estimates without requiring an API key.
    """
    text = f"{title} {description}".lower()

    base_minutes = {
        "project": 480,
        "exam": 540,
        "assignment": 180,
        "lab": 150,
        "quiz": 90,
        "reading": 75,
    }.get(task_type, 150)

    difficulty = {
        "project": 4,
        "exam": 4,
        "assignment": 3,
        "lab": 3,
        "quiz": 2,
        "reading": 2,
    }.get(task_type, 3)

    # Technical complexity indicators
    heavy_signals = [
        "kernel", "xv6", "scheduler", "concurrency", "mutex", "deadlock", "compiler",
        "neural", "reinforcement", "q-learning", "dynamic programming", "dp", "max-flow",
        "np-complete", "proof", "benchmark", "distributed", "raft", "paxos", "b+ tree",
        "query optimizer", "socket", "tcp", "congestion", "wireshark", "implementation",
        "پروژه", "کرنل", "زمان‌بند", "الگوریتم", "اثبات", "یادگیری", "شبکه", "میدترم", "پایان‌ترم",
    ]
    hits = sum(1 for kw in heavy_signals if kw in text)
    if hits >= 3:
        base_minutes = int(base_minutes * 1.35)
        difficulty = min(5, difficulty + 1)
    elif hits >= 1:
        base_minutes = int(base_minutes * 1.15)

    # Look for explicit problem counts (e.g., "6 problems", "10 questions")
    m_prob = re.search(r"(\d+)\s*(?:problems?|questions?|exercises?|tasks?|سوال|تمرین)", text)
    if m_prob:
        cnt = max(1, min(30, int(m_prob.group(1))))
        if task_type == "assignment":
            base_minutes = max(base_minutes, cnt * 40)

    # Round to nearest 30 minutes, clamp 30..1800
    est_minutes = max(30, min(1800, int(round(base_minutes / 30.0) * 30)))

    # Priority recommendation
    if task_type in ("exam", "project"):
        priority = "critical" if difficulty >= 4 else "high"
    elif difficulty >= 4 or est_minutes >= 240:
        priority = "high"
    elif task_type == "reading" and est_minutes <= 90:
        priority = "low"
    else:
        priority = "medium"

    subtasks = decompose_assignment(title, description, task_type, est_minutes)

    return {
        "estimated_minutes": est_minutes,
        "difficulty": difficulty,
        "recommended_priority": priority,
        "subtasks": subtasks,
        "complexity_signals": hits,
    }


def decompose_assignment(title: str, description: str, task_type: str, estimated_minutes: int) -> list[dict]:
    """Break a task into actionable, time-budgeted subtasks."""
    if task_type == "project":
        phases = [
            ("Read specification, starter code & define architecture", 0.15),
            ("Core implementation & milestone integration", 0.45),
            ("Edge-case testing, benchmarks & debugging", 0.25),
            ("Write report, clean repository & final verification", 0.15),
        ]
    elif task_type == "exam":
        phases = [
            ("Consolidate lecture slides & key formulas/definitions", 0.25),
            ("Review past problem sets & high-yield topics", 0.30),
            ("Timed mock exam practice", 0.30),
            ("Fix weak areas & quick final recap", 0.15),
        ]
    elif task_type == "lab":
        phases = [
            ("Environment setup & capture/dataset inspection", 0.20),
            ("Run experiments & collect metrics", 0.45),
            ("Analyze results & draft lab report", 0.35),
        ]
    elif task_type == "quiz":
        phases = [
            ("Skim key lecture notes & glossary", 0.50),
            ("Practice quick sample questions", 0.50),
        ]
    else:
        phases = [
            ("Understand prompt requirements & outline approach", 0.20),
            ("Solve core problems / draft main deliverable", 0.55),
            ("Proofread, verify correctness & format submission", 0.25),
        ]

    return [
        {
            "title": name,
            "minutes": max(15, int(round(estimated_minutes * frac / 15.0) * 15)),
            "done": False,
        }
        for name, frac in phases
    ]
