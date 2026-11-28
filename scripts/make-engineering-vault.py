"""One-off helper: create the NEW, separate Engineering Obsidian vault skeleton.

Run by you, outside Sage's runtime. Sage itself never calls this and never writes to the vault.

    python scripts/make-engineering-vault.py "D:\\Obsidian\\Engineering"            # dry run: prints what would be created
    python scripts/make-engineering-vault.py "D:\\Obsidian\\Engineering" --create   # creates it

Safety: refuses a path inside Sage's repository or data folder, never overwrites an existing file, and
never touches an existing vault (a target that already has a .obsidian folder is refused).
"""
import argparse
import sys
from pathlib import Path

TREE = {
    '00 - HOME': [],
    '01 - ENGINEERING KNOWLEDGE': {
        '01 - Fundamentals': {
            'Mathematics': ['Calculus', 'Linear Algebra', 'Differential Equations', 'Statistics', 'Numerical Methods'],
            'Physics': ['Mechanics', 'Thermodynamics', 'Electricity and Magnetism', 'Waves and Optics', 'Fluid Physics'],
            'Scientific Methods': [],
        },
        '02 - Chemical Engineering': ['Thermodynamics', 'Fluid Mechanics', 'Heat Transfer', 'Mass Transfer', 'Reaction Engineering',
                                      'Process Control', 'Separation Processes', 'Process Design', 'Process Safety'],
        '03 - Mechanical Engineering': ['Statics', 'Dynamics', 'Machine Design', 'Mechanics of Materials', 'Mechanical Components',
                                        'CAD and Technical Drawing', 'Manufacturing', 'Vibrations'],
        '04 - Electrical Engineering': ['Circuit Theory', 'Analog Electronics', 'Digital Electronics', 'Power Electronics', 'Microcontrollers',
                                        'PCB Design', 'Sensors and Instrumentation', 'Electrical Safety'],
        '05 - Materials Science': ['Metals', 'Polymers', 'Ceramics', 'Composites', 'Smart Materials', 'Material Properties', 'Material Testing'],
        '06 - Programming and Computer Science': ['Python', 'C and C++', 'Embedded Systems', 'Algorithms', 'Data Structures', 'Databases',
                                                  'Software Architecture'],
        '07 - Control Engineering and Robotics': ['Control Theory', 'PID Control', 'System Identification', 'Kinematics', 'Dynamics',
                                                  'Robotics', 'Autonomous Systems'],
        '08 - Machine Learning and AI': ['Linear Models', 'Neural Networks', 'Deep Learning', 'Signal Processing', 'Computer Vision',
                                         'Reinforcement Learning'],
        '09 - Manufacturing and Engineering Practice': ['3D Printing', 'CNC Machining', 'Welding and Joining', 'Prototyping',
                                                        'Design for Manufacturing', 'Quality and Reliability'],
    },
    '02 - UNIVERSITY': {
        'TU Eindhoven': {
            'Year 1': ['Q1', 'Q2', 'Q3', 'Q4'], 'Year 2': [], 'Year 3': [], 'Year 4': [],
            'Lectures': [], 'Assignments': [], 'Exams': [], 'Reference Material': [],
        },
    },
    '03 - PROJECTS': {
        'Active': ['LCE Walking Robot', 'ROV', 'Sage AI', 'EEG Machine Learning'],
        'On Hold': [], 'Completed': [], 'Project Ideas': [],
    },
    '04 - EXPERIMENTS AND LABORATORY': ['2026', '2027', '2028', 'Failed Experiments', 'Experimental Protocols'],
    '05 - CALCULATIONS AND SIMULATIONS': ['Hand Calculations', 'Python Models', 'MATLAB and Simulink', 'CAD and FEA', 'CFD',
                                          'Process Simulations', 'Design Verification'],
    '06 - RESEARCH LIBRARY': ['Research Papers', 'Books', 'Datasheets', 'Standards', 'Patents', 'Technical Articles', 'Useful Websites'],
    '07 - ENGINEERING JOURNAL': ['2026', '2027', '2028', 'Weekly Reflections', 'Lessons Learned'],
    '08 - DESIGN AND ENGINEERING DECISIONS': ['Design Decisions', 'Design Reviews', 'Failure Analysis', 'Risk Assessments', 'Requirements'],
    '09 - ENGINEERING TOOLS': ['Software', 'Equipment', 'Components', 'Materials Database', 'Suppliers'],
    '10 - TEMPLATES': [],
    '99 - ATTACHMENTS': ['Images', 'Diagrams', 'PDFs', 'CAD Exports', 'Data Files'],
}

HOME = {
    'Dashboard': '# Dashboard\n\nEntry point. See [[Project Overview]], [[Engineering Goals]], [[Learning Roadmap]] and [[Weekly Review]].\n',
    'Weekly Review': '# Weekly Review\n\n## Done\n\n## Learned\n\n## Next week\n',
    'Engineering Goals': '# Engineering Goals\n\n## This year\n\n## Longer term\n',
    'Project Overview': '# Project Overview\n\nActive projects live in `03 - PROJECTS/Active`.\n',
    'Learning Roadmap': '# Learning Roadmap\n\n## Now\n\n## Next\n\n## Later\n',
}

FM = '---\ntype: {kind}\ntags: []\ncreated: \nrelated: []\n---\n\n'
TEMPLATES = {
    'Project Template': ('project', '# Project name\n\n## Goal\n\n## Status\n\n## Requirements\n\n## Decisions\n\n## Results\n'),
    'Experiment Template': ('experiment', '# Experiment\n\n## Hypothesis\n\n## Setup\n\n## Procedure\n\n## Measurements\n\n## Result\n\n## Conclusion\n'),
    'Engineering Journal Template': ('journal', '# Journal entry\n\n## What I did\n\n## What I learned\n\n## Problems\n'),
    'Research Paper Template': ('paper', '# Title\n\nAuthors / year / link:\n\n## Summary\n\n## Key results\n\n## Relevance\n'),
    'Calculation Template': ('calculation', '# Calculation\n\n## Problem\n\n## Assumptions\n\n## Equations\n\n## Working\n\n## Result and units\n\n## Check\n'),
    'Component Template': ('component', '# Component\n\n## Part number / supplier\n\n## Key specs\n\n## Datasheet\n\n## Notes\n'),
    'Design Decision Template': ('decision', '# Decision\n\n## Context\n\n## Options\n\n## Decision\n\n## Consequences\n'),
    'Weekly Review Template': ('weekly-review', '# Weekly Review\n\n## Done\n\n## Learned\n\n## Next week\n'),
}


def walk(tree, base=()):
    if isinstance(tree, dict):
        for name, sub in tree.items():
            yield base + (name,)
            yield from walk(sub, base + (name,))
    else:
        for name in tree:
            yield base + (name,)


def plan():
    dirs = [p for p in walk(TREE)]
    files = {('00 - HOME', f'{n}.md'): FM.format(kind='home') + body for n, body in HOME.items()}
    files.update({('10 - TEMPLATES', f'{n}.md'): FM.format(kind=kind) + body for n, (kind, body) in TEMPLATES.items()})
    return dirs, files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--create', action='store_true')
    args = ap.parse_args()
    target = Path(args.path).expanduser().resolve()
    repo = Path(__file__).resolve().parents[1]
    if target == repo or repo in target.parents or target in repo.parents:
        sys.exit('Refused: the vault must be outside the Sage repository (and not contain it).')
    if (target / '.obsidian').exists():
        sys.exit('Refused: that folder is already an Obsidian vault. This script only creates a new one.')
    dirs, files = plan()
    print(f'{"Creating" if args.create else "Dry run:"} {target}  ({len(dirs)} folders, {len(files)} notes)')
    for parts in dirs:
        print('  [dir] ' + '/'.join(parts))
        if args.create:
            target.joinpath(*parts).mkdir(parents=True, exist_ok=True)
    for parts, text in files.items():
        print('  [md ] ' + '/'.join(parts))
        if args.create:
            file = target.joinpath(*parts)
            file.parent.mkdir(parents=True, exist_ok=True)
            if not file.exists():
                file.write_text(text, encoding='utf-8')
    if not args.create:
        print('\nNothing written. Re-run with --create to build it.')


if __name__ == '__main__':
    main()
