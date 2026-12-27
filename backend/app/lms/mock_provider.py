from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.lms.base import (
    LMSCredentials,
    LMSProvider,
    LMSSyncPayload,
    NormalizedAssignment,
    NormalizedAttachment,
    NormalizedCourse,
)


class AUTSandboxProvider(LMSProvider):
    """Realistic Amirkabir University of Technology Computer Engineering semester simulator.

    Allows immediate evaluation of every scheduling, calendar, risk, and AI feature
    without exposing live university credentials.
    """

    provider_id = "aut_sandbox"
    display_name = "AUT CE Semester Sandbox (Demo)"
    default_base_url = "https://courses.aut.ac.ir"
    description = (
        "Rich sandbox modeled after an AUT Computer Engineering semester (OS, Algorithms, Networks, "
        "Databases, AI, and Software Engineering) including Persian/English titles, exams, grades, and attachments."
    )
    supported_auth_methods = ["sandbox"]

    async def authenticate_and_fetch(self, credentials: LMSCredentials) -> LMSSyncPayload:
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

        def due(days: int, hour: int = 20) -> datetime:
            return (now + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)

        courses = [
            NormalizedCourse(
                external_id="aut_demo_os",
                code="CE-401",
                title="Operating Systems (سیستم‌های عامل)",
                instructor="Dr. H. Rahmani",
                term="Fall 2026",
                credits=3,
                color="#6366f1",
                lms_url="https://courses.aut.ac.ir/course/view.php?id=401",
            ),
            NormalizedCourse(
                external_id="aut_demo_algo",
                code="CE-312",
                title="Design of Algorithms (طراحی الگوریتم)",
                instructor="Dr. M. Shams",
                term="Fall 2026",
                credits=3,
                color="#0ea5e9",
                lms_url="https://courses.aut.ac.ir/course/view.php?id=312",
            ),
            NormalizedCourse(
                external_id="aut_demo_net",
                code="CE-421",
                title="Computer Networks (شبکه‌های کامپیوتری)",
                instructor="Dr. A. Mahdavi",
                term="Fall 2026",
                credits=3,
                color="#10b981",
                lms_url="https://courses.aut.ac.ir/course/view.php?id=421",
            ),
            NormalizedCourse(
                external_id="aut_demo_db",
                code="CE-345",
                title="Database Systems (پایگاه داده‌ها)",
                instructor="Dr. S. Kazemi",
                term="Fall 2026",
                credits=3,
                color="#f59e0b",
                lms_url="https://courses.aut.ac.ir/course/view.php?id=345",
            ),
            NormalizedCourse(
                external_id="aut_demo_ai",
                code="CE-417",
                title="Artificial Intelligence (هوش مصنوعی)",
                instructor="Dr. N. Hosseini",
                term="Fall 2026",
                credits=3,
                color="#ec4899",
                lms_url="https://courses.aut.ac.ir/course/view.php?id=417",
            ),
            NormalizedCourse(
                external_id="aut_demo_se",
                code="CE-380",
                title="Software Engineering Lab",
                instructor="Eng. R. Pourjavad",
                term="Fall 2026",
                credits=1,
                color="#8b5cf6",
                lms_url="https://courses.aut.ac.ir/course/view.php?id=380",
            ),
        ]

        assignments = [
            NormalizedAssignment(
                external_id="aut_demo_a1",
                course_external_id="aut_demo_os",
                title="xv6 Kernel Scheduler & Lottery Scheduling Project",
                description=(
                    "Modify the xv6 kernel process scheduler to support multi-level feedback queues and "
                    "lottery scheduling with syscall benchmarks, race-condition analysis, and a PDF report."
                ),
                task_type="project",
                deadline_at=due(4, 20),
                available_from=due(-7, 8),
                status="in_progress",
                academic_weight=15.0,
                attachments=[
                    NormalizedAttachment("xv6-project-spec-v2.pdf", "https://courses.aut.ac.ir/pluginfile.php/xv6-spec.pdf", 842100, "application/pdf"),
                    NormalizedAttachment("starter-patch.diff", "https://courses.aut.ac.ir/pluginfile.php/starter.diff", 18420, "text/plain"),
                ],
                lms_url="https://courses.aut.ac.ir/mod/assign/view.php?id=1001",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a2",
                course_external_id="aut_demo_algo",
                title="Problem Set 4 — Dynamic Programming & Graph Flows",
                description=(
                    "Solve 6 proof-heavy problems covering interval DP, bitmask TSP optimization, "
                    "Ford-Fulkerson max-flow cuts, and bipartite matching reductions."
                ),
                task_type="assignment",
                deadline_at=due(1, 19),
                available_from=due(-6, 8),
                status="pending",
                academic_weight=5.0,
                attachments=[
                    NormalizedAttachment("hw4_dp_flows.pdf", "https://courses.aut.ac.ir/pluginfile.php/hw4.pdf", 412000, "application/pdf"),
                ],
                lms_url="https://courses.aut.ac.ir/mod/assign/view.php?id=1002",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a3",
                course_external_id="aut_demo_net",
                title="Wireshark TCP Congestion Control Lab",
                description=(
                    "Capture and analyze Reno/Cubic congestion windows, triple-duplicate ACK recovery, "
                    "and RTT variance using packet traces."
                ),
                task_type="lab",
                deadline_at=due(2, 21),
                available_from=due(-5, 8),
                status="pending",
                academic_weight=6.0,
                attachments=[
                    NormalizedAttachment("tcp-trace.pcapng", "https://courses.aut.ac.ir/pluginfile.php/tcp.pcapng", 2400110, "application/octet-stream"),
                ],
                lms_url="https://courses.aut.ac.ir/mod/assign/view.php?id=1003",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a4",
                course_external_id="aut_demo_db",
                title="PostgreSQL Query Optimizer & B+ Tree Indexing Report",
                description=(
                    "Benchmark sequential scans vs composite B+ tree and GiST indexes on a 5M-row dataset. "
                    "Submit EXPLAIN ANALYZE graphs and normalization critique."
                ),
                task_type="assignment",
                deadline_at=due(6, 20),
                available_from=due(-4, 8),
                status="pending",
                academic_weight=8.0,
                lms_url="https://courses.aut.ac.ir/mod/assign/view.php?id=1004",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a5",
                course_external_id="aut_demo_ai",
                title="Midterm Exam — Search, CSP & Adversarial Games",
                description=(
                    "Closed-book midterm covering A* heuristics, arc consistency (AC-3), Minimax with "
                    "alpha-beta pruning, Expectimax, and MDP value iteration."
                ),
                task_type="exam",
                deadline_at=due(8, 10),
                available_from=due(-10, 8),
                status="pending",
                academic_weight=25.0,
                lms_url="https://courses.aut.ac.ir/mod/quiz/view.php?id=1005",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a6",
                course_external_id="aut_demo_se",
                title="Quiz 3 — REST Contracts & CI/CD Pipelines",
                description="Timed 30-minute online Moodle quiz covering OpenAPI schemas, integration tests, and Docker stages.",
                task_type="quiz",
                deadline_at=due(3, 18),
                available_from=due(1, 8),
                status="pending",
                academic_weight=4.0,
                lms_url="https://courses.aut.ac.ir/mod/quiz/view.php?id=1006",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a7",
                course_external_id="aut_demo_ai",
                title="Pacman Reinforcement Learning Agent (Q-Learning)",
                description=(
                    "Implement value iteration, tabular Q-learning, and approximate feature-based Q-learning "
                    "for the Pacman gridworld benchmark."
                ),
                task_type="project",
                deadline_at=due(11, 20),
                available_from=due(-2, 8),
                status="pending",
                academic_weight=12.0,
                attachments=[
                    NormalizedAttachment("rl_pacman_guide.pdf", "https://courses.aut.ac.ir/pluginfile.php/rl.pdf", 650200, "application/pdf"),
                ],
                lms_url="https://courses.aut.ac.ir/mod/assign/view.php?id=1007",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a8",
                course_external_id="aut_demo_net",
                title="DNS Resolver Socket Programming Mini-Task",
                description="Overdue warm-up assignment: build a UDP DNS query builder and cache TTL validator in Python.",
                task_type="assignment",
                deadline_at=due(-1, 20),
                available_from=due(-10, 8),
                status="overdue",
                academic_weight=3.0,
                lms_url="https://courses.aut.ac.ir/mod/assign/view.php?id=1008",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a9",
                course_external_id="aut_demo_algo",
                title="Problem Set 3 — Greedy & Divide-and-Conquer",
                description="Completed problem set graded with TA feedback.",
                task_type="assignment",
                deadline_at=due(-6, 20),
                available_from=due(-14, 8),
                status="graded",
                grade_score=18.5,
                grade_max=20.0,
                feedback="Clean exchange argument proof on Q3. Minor asymptotic slip on Q5 recurrence base case.",
                academic_weight=5.0,
                lms_url="https://courses.aut.ac.ir/mod/assign/view.php?id=1009",
            ),
            NormalizedAssignment(
                external_id="aut_demo_a10",
                course_external_id="aut_demo_db",
                title="ER Diagram & Relational Schema Design",
                description="Submitted entity-relationship modeling exercise for university registration system.",
                task_type="assignment",
                deadline_at=due(-3, 20),
                available_from=due(-12, 8),
                status="submitted",
                academic_weight=4.0,
                lms_url="https://courses.aut.ac.ir/mod/assign/view.php?id=1010",
            ),
        ]

        return LMSSyncPayload(
            courses=courses,
            assignments=assignments,
            user_display_name="AUT Computer Engineering Student",
            auth_method_used="sandbox",
            warnings=[],
        )
