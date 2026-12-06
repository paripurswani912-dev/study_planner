"""Idempotent seeder for GATE 2027 CS Syllabus + 3 PYQ Books topic targets.

Populates all 11 GATE CS subjects (Engineering & Discrete Mathematics, General
Aptitude, and the 9 core CS subjects from the official IIT Madras GATE 2027 CS
syllabus) along with all 472 numbered PYQ topics (3,823 total PYQ questions) and
configures Mathematics as the daily rotation anchor if unset.

Usage:
    .\\.venv\\Scripts\\python.exe scripts/seed_gate_2027_pyq.py
    .\\.venv\\Scripts\\python.exe scripts/seed_gate_2027_pyq.py --username pari
    .\\.venv\\Scripts\\python.exe scripts/seed_gate_2027_pyq.py --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

# Ensure project root is importable when invoked as `python scripts/seed_gate_2027_pyq.py`.
_ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from app import create_app
from app.extensions import db
from app.models.academics import GateRotationSetting, Subject, Topic
from app.models.user import User
from app.services.academics import ensure_default_tracks


@dataclass(frozen=True)
class ChapterSpec:
    book: str
    section_name: str
    prefix: str | None
    expected_total: int
    topics: tuple[tuple[str, str, int], ...]


@dataclass(frozen=True)
class SubjectSpec:
    code: str
    name: str
    category: str
    priority: int
    weightage_marks: str
    target_hours: str
    gate_section: str
    gate_2027_syllabus: str
    chapters: tuple[ChapterSpec, ...]


# Exact topic-wise PYQ counts from the 3 PYQ books + IIT Madras GATE 2027 CS Syllabus.
GATE_SUBJECT_CATALOG: tuple[SubjectSpec, ...] = (
    SubjectSpec(
        code="GATE-MATH",
        name="Engineering & Discrete Mathematics",
        category="Section 1: Mathematics",
        priority=3,
        weightage_marks="13.00",
        target_hours="110.00",
        gate_section="Section 1: Engineering Mathematics",
        gate_2027_syllabus=(
            "Discrete Mathematics: Propositional and first order logic. Sets, relations, "
            "functions, partial orders and lattices. Monoids, Groups. Graphs: connectivity, "
            "matching, colouring. Combinatorics: counting, recurrence relations, generating functions. "
            "Linear Algebra: Matrices, determinants, system of linear equations, eigenvalues and "
            "eigenvectors, LU decomposition. Calculus: Limits, continuity and differentiability, "
            "Maxima and minima, Mean value theorem, Integration. Probability and Statistics: "
            "Random variables, Uniform, normal, exponential, Poisson and binomial distributions. "
            "Mean, median, mode and standard deviation. Conditional probability and Bayes theorem."
        ),
        chapters=(
            ChapterSpec(
                book="Book 3",
                section_name="Discrete Mathematics: Combinatory",
                prefix="Combinatory",
                expected_total=51,
                topics=(
                    ("1.1", "Balls In Bins", 6),
                    ("1.2", "Combinatory", 18),
                    ("1.3", "Counting", 6),
                    ("1.4", "Generating Functions", 6),
                    ("1.5", "Modular Arithmetic", 2),
                    ("1.6", "Pigeonhole Principle", 2),
                    ("1.7", "Recurrence Relation", 7),
                    ("1.8", "Summation", 4),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="Discrete Mathematics: Graph Theory",
                prefix="Graph Theory",
                expected_total=88,
                topics=(
                    ("2.1", "Counting", 3),
                    ("2.2", "Degree of Graph", 13),
                    ("2.3", "Graph Algorithms", 1),
                    ("2.4", "Graph Coloring", 11),
                    ("2.5", "Graph Connectivity", 40),
                    ("2.6", "Graph Isomorphism", 4),
                    ("2.7", "Graph Matching", 2),
                    ("2.8", "Graph Planarity", 13),
                    ("2.9", "Jaccard Coefficient", 1),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="Discrete Mathematics: Mathematical Logic",
                prefix="Mathematical Logic",
                expected_total=78,
                topics=(
                    ("3.1", "First Order Logic", 35),
                    ("3.2", "Logical Reasoning", 3),
                    ("3.3", "Propositional Logic", 40),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="Discrete Mathematics: Set Theory & Algebra",
                prefix="Set Theory & Algebra",
                expected_total=173,
                topics=(
                    ("4.1", "Binary Operation", 8),
                    ("4.2", "Countable Uncountable Set", 2),
                    ("4.3", "Functions", 30),
                    ("4.4", "Group Theory", 33),
                    ("4.5", "Identify Function", 1),
                    ("4.6", "Lattice", 10),
                    ("4.7", "Mathematical Induction", 2),
                    ("4.8", "Number Theory", 7),
                    ("4.9", "Onto", 1),
                    ("4.10", "Partial Order", 10),
                    ("4.11", "Polynomials", 4),
                    ("4.12", "Relations", 38),
                    ("4.13", "Set Theory", 27),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="Engineering Mathematics: Calculus",
                prefix="Calculus",
                expected_total=69,
                topics=(
                    ("5.1", "Continuity", 11),
                    ("5.2", "Definite Integral", 4),
                    ("5.3", "Differentiation", 11),
                    ("5.4", "Integration", 11),
                    ("5.5", "Limits", 15),
                    ("5.6", "Maxima Minima", 14),
                    ("5.7", "Polynomials", 2),
                    ("5.8", "Summation", 1),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="Engineering Mathematics: Linear Algebra",
                prefix="Linear Algebra",
                expected_total=112,
                topics=(
                    ("6.1", "Cartesian Coordinates", 1),
                    ("6.2", "Determinant", 12),
                    ("6.3", "Eigen Value", 33),
                    ("6.4", "Gaussian Elimination", 1),
                    ("6.5", "Lu Decomposition", 3),
                    ("6.6", "Matrix", 24),
                    ("6.7", "Multiplicity", 1),
                    ("6.8", "Orthonormality", 2),
                    ("6.9", "Rank of Matrix", 7),
                    ("6.10", "Singular Value Decomposition", 1),
                    ("6.11", "Statistics", 2),
                    ("6.12", "Subspace", 1),
                    ("6.13", "System of Equations", 17),
                    ("6.14", "Vector Space", 7),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="Engineering Mathematics: Probability",
                prefix="Probability",
                expected_total=125,
                topics=(
                    ("7.1", "Bayes Theorem", 3),
                    ("7.2", "Bayesian Network", 2),
                    ("7.3", "Bernoulli Distribution", 2),
                    ("7.4", "Binomial Distribution", 6),
                    ("7.5", "Chi Square Distribution", 1),
                    ("7.6", "Conditional Probability", 14),
                    ("7.7", "Continuous Distribution", 1),
                    ("7.8", "Expectation", 15),
                    ("7.9", "Exponential Distribution", 6),
                    ("7.10", "Independent Events", 6),
                    ("7.11", "Normal Distribution", 4),
                    ("7.12", "Poisson Distribution", 5),
                    ("7.13", "Probability", 31),
                    ("7.14", "Probability Density Function", 1),
                    ("7.15", "Probability Distribution", 1),
                    ("7.16", "Random Variable", 10),
                    ("7.17", "Square Invariant", 1),
                    ("7.18", "Statistics", 3),
                    ("7.19", "Uniform Distribution", 11),
                    ("7.20", "Variance", 2),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-DL",
        name="Digital Logic",
        category="Section 2: Core CS",
        priority=2,
        weightage_marks="6.00",
        target_hours="45.00",
        gate_section="Section 2: Digital Logic",
        gate_2027_syllabus=(
            "Boolean algebra and minimization – algebraic technique, Karnaugh map, tabular method. "
            "Design of combinational and sequential circuits. Number representation and arithmetic "
            "(fixed and floating point)."
        ),
        chapters=(
            ChapterSpec(
                book="Book 2",
                section_name="Digital Logic",
                prefix=None,
                expected_total=313,
                topics=(
                    ("4.1", "Adder", 9),
                    ("4.2", "Array Multiplier", 2),
                    ("4.3", "Binary Codes", 1),
                    ("4.4", "Boolean Algebra", 34),
                    ("4.5", "Booths Algorithm", 7),
                    ("4.6", "Canonical Normal Form", 10),
                    ("4.7", "Carry Generator", 2),
                    ("4.8", "Circuit Output", 40),
                    ("4.9", "Combinational Circuit", 2),
                    ("4.10", "Conjunctive Normal Form", 1),
                    ("4.11", "Decoder", 3),
                    ("4.12", "Digital Circuits", 7),
                    ("4.13", "Digital Counter", 18),
                    ("4.14", "Dual Function", 1),
                    ("4.15", "Finite State Machines", 4),
                    ("4.16", "Fixed Point Representation", 2),
                    ("4.17", "Flip Flop", 7),
                    ("4.18", "Floating Point Representation", 8),
                    ("4.19", "Functional Completeness", 7),
                    ("4.20", "IEEE Representation", 14),
                    ("4.21", "K Map", 17),
                    ("4.22", "Little Endian Big Endian", 1),
                    ("4.23", "Memory Interfacing", 5),
                    ("4.24", "Min No Gates", 6),
                    ("4.25", "Min Products of Sum Form", 2),
                    ("4.26", "Min Sum of Products Form", 16),
                    ("4.27", "Multiplexer", 14),
                    ("4.28", "Number Representation", 57),
                    ("4.29", "Number System", 1),
                    ("4.30", "Prime Implicants", 2),
                    ("4.31", "ROM", 4),
                    ("4.32", "Reduction", 1),
                    ("4.33", "Ripple Counter Operation", 1),
                    ("4.34", "Shift Registers", 2),
                    ("4.35", "Static Hazard", 1),
                    ("4.36", "Synchronous Asynchronous Circuits", 4),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-COA",
        name="Computer Organization and Architecture",
        category="Section 3: Core CS",
        priority=2,
        weightage_marks="8.00",
        target_hours="65.00",
        gate_section="Section 3: Computer Organization and Architecture",
        gate_2027_syllabus=(
            "Instruction set and addressing modes. Design of arithmetic and logic unit (ALU). "
            "Design of control unit – hardwired and microprogrammed. Memory interfacing and "
            "hierarchy: performance, cache memory mapping. I/O interface (interrupt and DMA). "
            "Instruction pipelining, pipeline hazards."
        ),
        chapters=(
            ChapterSpec(
                book="Book 2",
                section_name="CO & Architecture",
                prefix=None,
                expected_total=251,
                topics=(
                    ("1.1", "Addressing Modes", 19),
                    ("1.2", "Average Memory Access Time", 3),
                    ("1.3", "Bit Vector", 1),
                    ("1.4", "CISC RISC Architecture", 2),
                    ("1.5", "Cache Memory", 69),
                    ("1.6", "Conflict Misses", 1),
                    ("1.7", "Control Unit", 1),
                    ("1.8", "DMA", 8),
                    ("1.9", "DRAM", 1),
                    ("1.10", "Data Dependency", 4),
                    ("1.11", "Data Hazards", 1),
                    ("1.12", "Data Path", 7),
                    ("1.13", "Direct Mapping", 5),
                    ("1.14", "Disk", 1),
                    ("1.15", "Hazards", 1),
                    ("1.16", "IO Handling", 8),
                    ("1.17", "Instruction Execution", 7),
                    ("1.18", "Instruction Format", 11),
                    ("1.19", "Instruction Set Architecture", 1),
                    ("1.20", "Interrupts", 10),
                    ("1.21", "Machine Instruction", 21),
                    ("1.22", "Memory Interfacing", 6),
                    ("1.23", "Microprogramming", 12),
                    ("1.24", "Pipelining", 39),
                    ("1.25", "Runtime Environment", 2),
                    ("1.26", "Speedup", 6),
                    ("1.27", "Stall", 1),
                    ("1.28", "Virtual Memory", 3),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-PDS",
        name="Programming and Data Structures",
        category="Section 4: Core CS",
        priority=3,
        weightage_marks="10.00",
        target_hours="75.00",
        gate_section="Section 4: Programming and Data Structures",
        gate_2027_syllabus=(
            "Programming in C. Recursion. Arrays, stacks, queues, linked lists, trees, "
            "binary search trees, binary heaps, graphs."
        ),
        chapters=(
            ChapterSpec(
                book="Book 1",
                section_name="Programming and DS: Data Structures",
                prefix="Data Structures",
                expected_total=238,
                topics=(
                    ("3.1", "AVL Tree", 6),
                    ("3.2", "Abstract Data Type", 1),
                    ("3.3", "Array", 13),
                    ("3.4", "Binary Heap", 30),
                    ("3.5", "Binary Search Tree", 36),
                    ("3.6", "Binary Tree", 53),
                    ("3.7", "Data Structures", 4),
                    ("3.8", "Hashing", 15),
                    ("3.9", "Infix Prefix", 4),
                    ("3.10", "Linked List", 24),
                    ("3.11", "Priority Queue", 2),
                    ("3.12", "Queue", 15),
                    ("3.13", "Stack", 19),
                    ("3.14", "Time Complexity", 1),
                    ("3.15", "Tree", 13),
                    ("3.16", "Tree Traversal", 1),
                    ("3.17", "Uniform Hashing", 1),
                ),
            ),
            ChapterSpec(
                book="Book 1",
                section_name="Programming and DS: Programming",
                prefix="Programming",
                expected_total=1,
                topics=(("4.1", "Output", 1),),
            ),
            ChapterSpec(
                book="Book 1",
                section_name="Programming: Programming in C",
                prefix="C Programming",
                expected_total=131,
                topics=(
                    ("5.1", "Aliasing", 1),
                    ("5.2", "Array", 13),
                    ("5.3", "Functions", 2),
                    ("5.4", "Goto", 2),
                    ("5.5", "Identify Function", 6),
                    ("5.6", "Loop Invariants", 8),
                    ("5.7", "Output", 8),
                    ("5.8", "Parameter Passing", 12),
                    ("5.9", "Pointers", 15),
                    ("5.10", "Programming Constructs", 1),
                    ("5.11", "Programming In C", 29),
                    ("5.12", "Programming Paradigms", 2),
                    ("5.13", "Recursion", 19),
                    ("5.14", "Runtime Environment", 1),
                    ("5.15", "Strings", 2),
                    ("5.16", "Structure", 5),
                    ("5.17", "Switch Case", 2),
                    ("5.18", "Type Checking", 1),
                    ("5.19", "Union", 1),
                    ("5.20", "Variable Binding", 1),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-ALG",
        name="Algorithms",
        category="Section 5: Core CS",
        priority=3,
        weightage_marks="8.00",
        target_hours="75.00",
        gate_section="Section 5: Algorithms",
        gate_2027_syllabus=(
            "Searching, sorting, hashing. Asymptotic worst case time and space complexity. "
            "Algorithm design techniques: greedy, dynamic programming and divide-and-conquer. "
            "Graph traversals, minimum spanning trees, shortest paths."
        ),
        chapters=(
            ChapterSpec(
                book="Book 1",
                section_name="Algorithms",
                prefix=None,
                expected_total=358,
                topics=(
                    ("1.1", "Algorithm Design", 8),
                    ("1.2", "Algorithm Design Techniques", 9),
                    ("1.3", "Asymptotic Notations", 22),
                    ("1.4", "Bellman Ford", 2),
                    ("1.5", "Binary Heap", 1),
                    ("1.6", "Binary Search", 4),
                    ("1.7", "Binary Search Tree", 3),
                    ("1.8", "Binary Tree", 1),
                    ("1.9", "Breadth First Search", 3),
                    ("1.10", "Bubble Sort", 1),
                    ("1.11", "Computer Science", 1),
                    ("1.12", "Depth First Search", 2),
                    ("1.13", "Dijkstras Algorithm", 5),
                    ("1.14", "Directed Acyclic Graph", 2),
                    ("1.15", "Double Hashing", 2),
                    ("1.16", "Dynamic Programming", 10),
                    ("1.17", "Graph Algorithms", 11),
                    ("1.18", "Graph Search", 23),
                    ("1.19", "Greedy Algorithms", 5),
                    ("1.20", "Hashing", 6),
                    ("1.21", "Heap Sort", 2),
                    ("1.22", "Huffman Code", 6),
                    ("1.23", "Identify Function", 38),
                    ("1.24", "Insertion Sort", 2),
                    ("1.25", "Inversion", 2),
                    ("1.26", "Linear Probing", 2),
                    ("1.27", "Matrix Chain Ordering", 3),
                    ("1.28", "Maximum Minimum", 1),
                    ("1.29", "Merge Sort", 4),
                    ("1.30", "Merging", 2),
                    ("1.31", "Minimum Spanning Tree", 35),
                    ("1.32", "Number of Swap", 1),
                    ("1.33", "Prims Algorithm", 2),
                    ("1.34", "Quick Sort", 15),
                    ("1.35", "Recurrence Relation", 36),
                    ("1.36", "Recursion", 5),
                    ("1.37", "Searching", 8),
                    ("1.38", "Selection Sort", 2),
                    ("1.39", "Shortest Path", 8),
                    ("1.40", "Sorting", 22),
                    ("1.41", "Space Complexity", 1),
                    ("1.42", "Strongly Connected Components", 3),
                    ("1.43", "Time Complexity", 31),
                    ("1.44", "Topological Sort", 4),
                    ("1.45", "Tree Traversal", 1),
                    ("1.46", "Uniform Hashing", 1),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-TOC",
        name="Theory of Computation",
        category="Section 6: Core CS",
        priority=2,
        weightage_marks="8.00",
        target_hours="65.00",
        gate_section="Section 6: Theory of Computation",
        gate_2027_syllabus=(
            "Regular expressions and finite automata. Context-free grammars and push-down automata. "
            "Regular and context-free languages, pumping lemma. Turing machines and undecidability."
        ),
        chapters=(
            ChapterSpec(
                book="Book 1",
                section_name="Theory of Computation",
                prefix=None,
                expected_total=293,
                topics=(
                    ("6.1", "Closure Property", 10),
                    ("6.2", "Context Free Grammar", 2),
                    ("6.3", "Context Free Language", 35),
                    ("6.4", "Countable Uncountable Set", 3),
                    ("6.5", "Decidability", 30),
                    ("6.6", "Dpda", 1),
                    ("6.7", "Finite Automata", 43),
                    ("6.8", "Finite State Machines", 1),
                    ("6.9", "Identify Class Language", 31),
                    ("6.10", "Medium", 1),
                    ("6.11", "Minimal State Automata", 25),
                    ("6.12", "Non Determinism", 6),
                    ("6.13", "Number of States", 2),
                    ("6.14", "Pumping Lemma", 2),
                    ("6.15", "Pushdown Automata", 15),
                    ("6.16", "Recursive and Recursively Enumerable Languages", 16),
                    ("6.17", "Reduction", 2),
                    ("6.18", "Regular Expression", 29),
                    ("6.19", "Regular Grammar", 3),
                    ("6.20", "Regular Language", 35),
                    ("6.21", "Turing Machine", 1),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-CD",
        name="Compiler Design",
        category="Section 7: Core CS",
        priority=2,
        weightage_marks="5.00",
        target_hours="45.00",
        gate_section="Section 7: Compiler Design",
        gate_2027_syllabus=(
            "Lexical analysis, parsing, syntax-directed translation. Runtime environments. "
            "Intermediate code generation. Local optimisation, Data flow analyses: constant "
            "propagation, liveness analysis, common sub expression elimination."
        ),
        chapters=(
            ChapterSpec(
                book="Book 1",
                section_name="Compiler Design",
                prefix=None,
                expected_total=242,
                topics=(
                    ("2.1", "Abstract Syntax Tree", 1),
                    ("2.2", "Ambiguous Grammar", 2),
                    ("2.3", "Assembler", 9),
                    ("2.4", "Backpatching", 1),
                    ("2.5", "Basic Blocks", 2),
                    ("2.6", "Code Optimization", 8),
                    ("2.7", "Compilation Phases", 13),
                    ("2.8", "Compiler tokenization", 1),
                    ("2.9", "Directed Acyclic Graph", 2),
                    ("2.10", "Expression Evaluation", 2),
                    ("2.11", "First and Follow", 6),
                    ("2.12", "Grammar", 47),
                    ("2.13", "Intermediate Code", 11),
                    ("2.14", "LR Parser", 20),
                    ("2.15", "Lexical Analysis", 6),
                    ("2.16", "Linker", 3),
                    ("2.17", "Live Variable Analysis", 3),
                    ("2.18", "Ll Parser", 2),
                    ("2.19", "Macros", 4),
                    ("2.20", "Operator Precedence", 9),
                    ("2.21", "Parameter Passing", 14),
                    ("2.22", "Parsing", 22),
                    ("2.23", "Register Allocation", 6),
                    ("2.24", "Runtime Environment", 22),
                    ("2.25", "Static Single Assignment", 3),
                    ("2.26", "Symbol Table", 1),
                    ("2.27", "Syntax Directed Translation", 19),
                    ("2.28", "Variable Scope", 2),
                    ("2.29", "Viable Prefix", 1),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-OS",
        name="Operating System",
        category="Section 8: Core CS",
        priority=3,
        weightage_marks="9.00",
        target_hours="75.00",
        gate_section="Section 8: Operating System",
        gate_2027_syllabus=(
            "System calls, processes, threads, inter-process communication, concurrency and "
            "synchronization. Deadlock. CPU and I/O scheduling. Memory management and virtual "
            "memory. File systems."
        ),
        chapters=(
            ChapterSpec(
                book="Book 2",
                section_name="Operating System",
                prefix=None,
                expected_total=343,
                topics=(
                    ("5.1", "Bankers Algorithm", 2),
                    ("5.2", "Best Fit", 1),
                    ("5.3", "Context Switch", 4),
                    ("5.4", "DMA", 1),
                    ("5.5", "Deadlock Prevention Avoidance Detection", 4),
                    ("5.6", "Demand Paging", 3),
                    ("5.7", "Disk", 30),
                    ("5.8", "Disk Scheduling", 16),
                    ("5.9", "File System", 7),
                    ("5.10", "Fork System Call", 8),
                    ("5.11", "IO Handling", 7),
                    ("5.12", "Input Output", 1),
                    ("5.13", "Inter Process Communication", 1),
                    ("5.14", "Interrupts", 6),
                    ("5.15", "Least Recently Used", 1),
                    ("5.16", "Linked Allocation", 1),
                    ("5.17", "Memory Management", 9),
                    ("5.18", "Multilevel Paging", 1),
                    ("5.19", "OS Protection", 3),
                    ("5.20", "Page Replacement", 31),
                    ("5.21", "Precedence Graph", 3),
                    ("5.22", "Process", 5),
                    ("5.23", "Process Scheduling", 49),
                    ("5.24", "Process Synchronization", 52),
                    ("5.25", "Resource Allocation", 27),
                    ("5.26", "Resource Allocation Graph", 1),
                    ("5.27", "Round Robin Scheduling", 1),
                    ("5.28", "Semaphore", 11),
                    ("5.29", "Srtf", 1),
                    ("5.30", "System Calls", 1),
                    ("5.31", "Threads", 10),
                    ("5.32", "Translation Lookaside Buffer", 2),
                    ("5.33", "Virtual Memory", 43),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-DBMS",
        name="Databases",
        category="Section 9: Core CS",
        priority=3,
        weightage_marks="8.00",
        target_hours="65.00",
        gate_section="Section 9: Databases",
        gate_2027_syllabus=(
            "ER-model. Relational model: relational algebra, tuple calculus, SQL. Integrity "
            "constraints, normal forms. File organization, indexing (e.g., B and B+ trees). "
            "Transactions and concurrency control."
        ),
        chapters=(
            ChapterSpec(
                book="Book 2",
                section_name="Databases",
                prefix=None,
                expected_total=302,
                topics=(
                    ("3.1", "Armstrong Axioms", 1),
                    ("3.2", "B Tree", 32),
                    ("3.3", "Candidate Key", 7),
                    ("3.4", "Conflict Serializable", 12),
                    ("3.5", "Database Design", 1),
                    ("3.6", "Database Normalization", 56),
                    ("3.7", "Database Schema", 1),
                    ("3.8", "Decomposition", 1),
                    ("3.9", "ER Diagram", 12),
                    ("3.10", "Functional Dependency", 3),
                    ("3.11", "Indexing", 15),
                    ("3.12", "Joins", 7),
                    ("3.13", "Multivalued Dependency 4nf", 1),
                    ("3.14", "Natural Join", 3),
                    ("3.15", "Normal Forms", 1),
                    ("3.16", "Query", 3),
                    ("3.17", "Referential Integrity", 6),
                    ("3.18", "Relational Algebra", 33),
                    ("3.19", "Relational Calculus", 13),
                    ("3.20", "Relational Model", 2),
                    ("3.21", "SQL", 58),
                    ("3.22", "Safe Query", 1),
                    ("3.23", "Super Key", 1),
                    ("3.24", "Timestamp Ordering", 1),
                    ("3.25", "Transaction and Concurrency", 27),
                    ("3.26", "Tuple Relational Calculus", 3),
                    ("3.27", "Two Phase Locking Protocol", 1),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-CN",
        name="Computer Networks",
        category="Section 10: Core CS",
        priority=3,
        weightage_marks="8.00",
        target_hours="70.00",
        gate_section="Section 10: Computer Networks",
        gate_2027_syllabus=(
            "Principles of Layering; Basics of switching (circuit, packet and virtual circuit) and "
            "performance metrics; Data link layer: error detection, Medium Access Control, Ethernet; "
            "Distance vector and link state routing; IPv4 - Fragmentation, CIDR Notation, Network "
            "Address Translation; TCP- flow control and congestion control, socket API; DNS and HTTP."
        ),
        chapters=(
            ChapterSpec(
                book="Book 2",
                section_name="Computer Networks",
                prefix=None,
                expected_total=226,
                topics=(
                    ("2.1", "Application Layer Protocols", 13),
                    ("2.2", "Arp", 1),
                    ("2.3", "Bit Stuffing", 2),
                    ("2.4", "Bridges", 3),
                    ("2.5", "CRC Polynomial", 5),
                    ("2.6", "CSMA CD", 6),
                    ("2.7", "Channel Utilization", 1),
                    ("2.8", "Communication", 4),
                    ("2.9", "Congestion Control", 9),
                    ("2.10", "Data Communication", 1),
                    ("2.11", "Distance Vector Routing", 8),
                    ("2.12", "Error Detection", 8),
                    ("2.13", "Ethernet", 7),
                    ("2.14", "Fragmentation", 5),
                    ("2.15", "Hamming Code", 2),
                    ("2.16", "IP Addressing", 8),
                    ("2.17", "IP Packet", 12),
                    ("2.18", "Icmp", 1),
                    ("2.19", "LAN Technologies", 7),
                    ("2.20", "MAC Protocol", 4),
                    ("2.21", "Network Flow", 4),
                    ("2.22", "Network Layer", 6),
                    ("2.23", "Network Protocols", 11),
                    ("2.24", "Network Switching", 4),
                    ("2.25", "Osi Model", 1),
                    ("2.26", "Probability", 1),
                    ("2.27", "Pure Aloha", 1),
                    ("2.28", "Routing", 14),
                    ("2.29", "Routing Protocols", 1),
                    ("2.30", "Sliding Window", 16),
                    ("2.31", "Slotted Aloha", 1),
                    ("2.32", "Sockets", 4),
                    ("2.33", "Stop and Wait", 6),
                    ("2.34", "Subnetting", 21),
                    ("2.35", "TCP", 20),
                    ("2.36", "Token Bucket", 2),
                    ("2.37", "UDP", 4),
                    ("2.38", "Wrap Around Time", 2),
                ),
            ),
        ),
    ),
    SubjectSpec(
        code="GATE-GA",
        name="General Aptitude",
        category="General Aptitude",
        priority=3,
        weightage_marks="15.00",
        target_hours="55.00",
        gate_section="General Aptitude",
        gate_2027_syllabus=(
            "Verbal Aptitude, Quantitative Aptitude, Analytical Aptitude, and Spatial Aptitude "
            "(15 marks across all GATE papers)."
        ),
        chapters=(
            ChapterSpec(
                book="Book 3",
                section_name="General Aptitude: Analytical Aptitude",
                prefix="Analytical",
                expected_total=48,
                topics=(
                    ("8.1", "Age Relation", 2),
                    ("8.2", "Analogy", 1),
                    ("8.3", "Code Words", 2),
                    ("8.4", "Coding Decoding", 1),
                    ("8.5", "Direction Sense", 5),
                    ("8.6", "Family Relationship", 1),
                    ("8.7", "Logical Inference", 1),
                    ("8.8", "Logical Reasoning", 18),
                    ("8.9", "Number Relations", 1),
                    ("8.10", "Odd One", 2),
                    ("8.11", "Passage Reading", 2),
                    ("8.12", "Round Table Arrangement", 1),
                    ("8.13", "Seating Arrangement", 1),
                    ("8.14", "Sequence Series", 3),
                    ("8.15", "Statements Follow", 7),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="General Aptitude: Quantitative Aptitude",
                prefix="Quantitative",
                expected_total=197,
                topics=(
                    ("9.1", "No Classified Topic", 1),
                    ("9.2", "Absolute Value", 5),
                    ("9.3", "Algebra", 1),
                    ("9.4", "Alligation Mixture", 2),
                    ("9.5", "Area", 1),
                    ("9.6", "Arithmetic Series", 3),
                    ("9.7", "Average", 1),
                    ("9.8", "Bar Graph", 4),
                    ("9.9", "Bayes Theorem", 1),
                    ("9.10", "Cartesian Coordinates", 4),
                    ("9.11", "Circle", 3),
                    ("9.12", "Clock Time", 1),
                    ("9.13", "Combinatory", 5),
                    ("9.14", "Compound Interest", 3),
                    ("9.15", "Conditional Probability", 2),
                    ("9.16", "Contour Plots", 2),
                    ("9.17", "Cost Market Price", 4),
                    ("9.18", "Cubes", 2),
                    ("9.19", "Currency Notes", 1),
                    ("9.20", "Data Interpretation", 3),
                    ("9.21", "Digital Image Processing", 1),
                    ("9.22", "Factors", 3),
                    ("9.23", "Fractions", 1),
                    ("9.24", "Functions", 7),
                    ("9.25", "Geometry", 5),
                    ("9.26", "Graph Coloring", 1),
                    ("9.27", "Line Graph", 5),
                    ("9.28", "Logarithms", 6),
                    ("9.29", "Maps", 1),
                    ("9.30", "Maxima Minima", 4),
                    ("9.31", "Mensuration", 1),
                    ("9.32", "Modular Arithmetic", 1),
                    ("9.33", "Number Representation", 1),
                    ("9.34", "Number Series", 5),
                    ("9.35", "Number System", 4),
                    ("9.36", "Number Theory", 2),
                    ("9.37", "Numerical Computation", 9),
                    ("9.38", "Percentage", 8),
                    ("9.39", "Permutation and Combination", 4),
                    ("9.40", "Pie Chart", 5),
                    ("9.41", "Polynomials", 1),
                    ("9.42", "Powers", 1),
                    ("9.43", "Prime Numbers", 1),
                    ("9.44", "Probability", 17),
                    ("9.45", "Profit Loss", 3),
                    ("9.46", "Quadratic Equations", 6),
                    ("9.47", "Radar Chart", 1),
                    ("9.48", "Ratio Proportion", 9),
                    ("9.49", "Sequence Series", 4),
                    ("9.50", "Shortest Path", 1),
                    ("9.51", "Speed Time Distance", 4),
                    ("9.52", "Statistics", 3),
                    ("9.53", "System of Equations", 1),
                    ("9.54", "Tables", 1),
                    ("9.55", "Tabular Data", 7),
                    ("9.56", "Triangles", 3),
                    ("9.57", "Venn Diagram", 7),
                    ("9.58", "Volume", 1),
                    ("9.59", "Work Time", 3),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="General Aptitude: Spatial Aptitude",
                prefix="Spatial",
                expected_total=19,
                topics=(
                    ("10.1", "3d Structure", 1),
                    ("10.2", "Assembling", 1),
                    ("10.3", "Assembling Pieces", 1),
                    ("10.4", "Image Rotation", 3),
                    ("10.5", "Mirror Image", 1),
                    ("10.6", "Paper Folding", 5),
                    ("10.7", "Patterns In Three Dimensions", 3),
                    ("10.8", "Patterns In Two Dimensions", 4),
                ),
            ),
            ChapterSpec(
                book="Book 3",
                section_name="General Aptitude: Verbal Aptitude",
                prefix="Verbal",
                expected_total=165,
                topics=(
                    ("11.1", "Antonyms", 7),
                    ("11.2", "Articles", 2),
                    ("11.3", "Comparative Forms", 2),
                    ("11.4", "English Grammar", 5),
                    ("11.5", "Grammatical Error", 6),
                    ("11.6", "Incorrect Sentence Part", 5),
                    ("11.7", "Most Appropriate Word", 47),
                    ("11.8", "Narrative Sequencing", 1),
                    ("11.9", "Passage Reading", 23),
                    ("11.10", "Phrase Meaning", 5),
                    ("11.11", "Prepositions", 1),
                    ("11.12", "Sentence Ordering", 2),
                    ("11.13", "Statement Sufficiency", 2),
                    ("11.14", "Statements Follow", 1),
                    ("11.15", "Synonyms", 13),
                    ("11.16", "Tenses", 9),
                    ("11.17", "Verbal Reasoning", 15),
                    ("11.18", "Word Meaning", 5),
                    ("11.19", "Word Pairs", 14),
                ),
            ),
        ),
    ),
)

DEFAULT_ROTATION_CODES: tuple[str, ...] = (
    "GATE-PDS",
    "GATE-ALG",
    "GATE-DL",
    "GATE-COA",
    "GATE-TOC",
    "GATE-CD",
    "GATE-OS",
    "GATE-DBMS",
    "GATE-CN",
    "GATE-GA",
)


def format_topic_title(prefix: str | None, name: str) -> str:
    """Build a concise, unique topic title for display in the GATE workspace."""
    return f"{prefix}: {name}" if prefix else name


def iter_subject_topics(spec: SubjectSpec) -> Iterable[tuple[str, int, str]]:
    """Yield (title, pyq_target_count, notes) for all numbered PYQ topics in a subject."""
    for ch in spec.chapters:
        for num, raw_name, count in ch.topics:
            title = format_topic_title(ch.prefix, raw_name)
            notes = f"{ch.book} • {ch.section_name} ({num}) • Target: {count} PYQs"
            yield title, count, notes


def validate_catalog() -> dict[str, int]:
    """Assert internal consistency of all subject and PYQ book totals."""
    seen_codes: set[str] = set()
    seen_names: set[str] = set()
    total_topics = 0
    total_pyqs = 0

    for spec in GATE_SUBJECT_CATALOG:
        assert spec.code not in seen_codes, f"Duplicate subject code: {spec.code}"
        assert spec.name.lower() not in seen_names, f"Duplicate subject name: {spec.name}"
        seen_codes.add(spec.code)
        seen_names.add(spec.name.lower())

        seen_titles: set[str] = set()
        for ch in spec.chapters:
            ch_sum = 0
            for num, raw_name, count in ch.topics:
                assert count > 0, f"Invalid non-positive count for {num} {raw_name}"
                title = format_topic_title(ch.prefix, raw_name)
                assert len(title) <= 200, f"Title exceeds 200 chars: {title}"
                key = title.lower()
                assert key not in seen_titles, f"Duplicate title in {spec.name}: {title}"
                seen_titles.add(key)
                ch_sum += count
                total_topics += 1
            assert ch_sum == ch.expected_total, (
                f"{spec.name} / {ch.section_name}: sum {ch_sum} != expected {ch.expected_total}"
            )
            total_pyqs += ch_sum

    return {
        "subjects": len(GATE_SUBJECT_CATALOG),
        "topics": total_topics,
        "pyqs": total_pyqs,
    }


def _find_existing_subject(
    existing_subjects: list[Subject], spec: SubjectSpec
) -> Subject | None:
    for subj in existing_subjects:
        if subj.code and subj.code.strip().upper() == spec.code.upper():
            return subj
    target_name = spec.name.lower()
    for subj in existing_subjects:
        if subj.name.strip().lower() == target_name:
            return subj
    return None


def seed_gate_data(
    user_id: uuid.UUID,
    *,
    dry_run: bool = False,
    reset_existing_targets: bool = False,
) -> dict[str, int | bool | str]:
    """Idempotently seed GATE 2027 subjects, PYQ topics, and rotation settings."""
    validate_catalog()
    tracks = ensure_default_tracks(user_id)
    gate_track = next((t for t in tracks if t.slug == "gate"), None)
    if gate_track is None:
        raise RuntimeError("GATE track could not be resolved for user.")

    existing_subjects = Subject.query.filter_by(
        user_id=user_id, track_id=gate_track.id, deleted_at=None
    ).all()

    subjects_created = 0
    subjects_updated = 0
    topics_created = 0
    topics_updated = 0
    topics_preserved = 0
    total_target_pyqs = 0
    subjects_by_code: dict[str, Subject] = {}

    for spec in GATE_SUBJECT_CATALOG:
        subject_pyqs = sum(ch.expected_total for ch in spec.chapters)
        total_target_pyqs += subject_pyqs
        meta_update = {
            "gate_section": spec.gate_section,
            "gate_2027_syllabus": spec.gate_2027_syllabus,
            "expected_pyq_total": subject_pyqs,
            "book_chapters": [
                {
                    "book": ch.book,
                    "section": ch.section_name,
                    "pyq_total": ch.expected_total,
                    "topics_count": len(ch.topics),
                }
                for ch in spec.chapters
            ],
        }

        subj = _find_existing_subject(existing_subjects, spec)
        if subj is None:
            subj = Subject(
                user_id=user_id,
                track_id=gate_track.id,
                name=spec.name,
                code=spec.code,
                semester="GATE 2027",
                weightage_marks=Decimal(spec.weightage_marks),
                category=spec.category,
                priority=spec.priority,
                target_hours=Decimal(spec.target_hours),
                status="active",
                metadata_json=meta_update,
            )
            if not dry_run:
                db.session.add(subj)
                db.session.flush()
            existing_subjects.append(subj)
            subjects_created += 1
        else:
            changed = False
            if not subj.code:
                subj.code = spec.code
                changed = True
            if not subj.semester:
                subj.semester = "GATE 2027"
                changed = True
            if not subj.category:
                subj.category = spec.category
                changed = True
            if subj.weightage_marks is None:
                subj.weightage_marks = Decimal(spec.weightage_marks)
                changed = True
            if subj.target_hours is None:
                subj.target_hours = Decimal(spec.target_hours)
                changed = True
            merged_meta = dict(subj.metadata_json or {})
            if any(merged_meta.get(k) != v for k, v in meta_update.items()):
                merged_meta.update(meta_update)
                subj.metadata_json = merged_meta
                changed = True
            if changed:
                subjects_updated += 1

        subjects_by_code[spec.code] = subj

        existing_topics = (
            Topic.query.filter_by(user_id=user_id, subject_id=subj.id, deleted_at=None).all()
            if subj.id is not None
            else []
        )
        topics_by_title = {t.title.strip().lower(): t for t in existing_topics}

        for sort_idx, (title, pyq_count, notes) in enumerate(iter_subject_topics(spec), start=1):
            existing_topic = topics_by_title.get(title.lower())
            if existing_topic is None:
                topic = Topic(
                    user_id=user_id,
                    subject_id=subj.id,
                    title=title,
                    sort_order=sort_idx,
                    notes=notes,
                    concept_status="not_started",
                    pyq_status="not_started",
                    pyq_solved_count=0,
                    pyq_target_count=pyq_count,
                    revision_status="none",
                    confidence_level=0,
                    is_weak=False,
                )
                if not dry_run:
                    db.session.add(topic)
                topics_created += 1
            else:
                updated = False
                if existing_topic.pyq_target_count is None or reset_existing_targets:
                    if existing_topic.pyq_target_count != pyq_count:
                        existing_topic.pyq_target_count = pyq_count
                        updated = True
                if not existing_topic.notes:
                    existing_topic.notes = notes
                    updated = True
                if updated:
                    topics_updated += 1
                else:
                    topics_preserved += 1

    # Configure GATE daily rotation if unset, preserving any user customizations.
    rotation = GateRotationSetting.query.filter_by(user_id=user_id).first()
    rotation_configured = False
    if rotation is None:
        rotation = GateRotationSetting(user_id=user_id, anchor_daily_minutes=60, rotation_order=[])
        if not dry_run:
            db.session.add(rotation)

    math_subj = subjects_by_code.get("GATE-MATH")
    if rotation.anchor_subject_id is None and math_subj is not None and math_subj.id is not None:
        rotation.anchor_subject_id = math_subj.id
        rotation_configured = True

    if not rotation.rotation_order:
        rot_ids = [
            str(subjects_by_code[code].id)
            for code in DEFAULT_ROTATION_CODES
            if code in subjects_by_code and subjects_by_code[code].id is not None
        ]
        if rot_ids:
            rotation.rotation_order = rot_ids
            rotation.current_index = 0
            rotation_configured = True

    if dry_run:
        db.session.rollback()
    else:
        db.session.commit()

    return {
        "dry_run": dry_run,
        "subjects_created": subjects_created,
        "subjects_updated": subjects_updated,
        "topics_created": topics_created,
        "topics_updated": topics_updated,
        "topics_preserved": topics_preserved,
        "total_target_pyqs": total_target_pyqs,
        "rotation_configured": rotation_configured,
    }


def _resolve_target_user(
    *, username: str | None = None, email: str | None = None, user_id: str | None = None
) -> User:
    if user_id:
        user = db.session.get(User, uuid.UUID(user_id))
        if not user:
            raise SystemExit(f"No user found with id={user_id}")
        return user
    if username:
        user = User.query.filter_by(username=username.strip()).first()
        if not user:
            raise SystemExit(f"No user found with username={username!r}")
        return user
    if email:
        user = User.query.filter_by(email=email.strip().lower()).first()
        if not user:
            raise SystemExit(f"No user found with email={email!r}")
        return user

    users = User.query.order_by(User.created_at.asc()).all()
    if not users:
        raise SystemExit("No users exist in database. Register an account first.")
    if len(users) > 1:
        names = ", ".join(f"{u.username} ({u.id})" for u in users)
        raise SystemExit(f"Multiple users exist; pass --username or --user-id: {names}")
    return users[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed GATE 2027 CS Syllabus & PYQ topics.")
    parser.add_argument("--config", default="development", help="Flask config name (default: development)")
    parser.add_argument("--username", help="Target user's username")
    parser.add_argument("--email", help="Target user's email")
    parser.add_argument("--user-id", help="Target user's UUID")
    parser.add_argument("--dry-run", action="store_true", help="Validate and simulate without committing")
    args = parser.parse_args(argv)

    app = create_app(args.config)
    with app.app_context():
        user = _resolve_target_user(
            username=args.username, email=args.email, user_id=args.user_id
        )
        summary = seed_gate_data(user.id, dry_run=args.dry_run)
        print(
            f"GATE 2027 seed complete for user={user.username} ({user.id}): "
            f"subjects +{summary['subjects_created']} (~{summary['subjects_updated']}), "
            f"topics +{summary['topics_created']} (~{summary['topics_updated']}, "
            f"preserved {summary['topics_preserved']}), "
            f"PYQ total={summary['total_target_pyqs']}, "
            f"rotation_configured={summary['rotation_configured']}, "
            f"dry_run={summary['dry_run']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
