#!/usr/bin/env python3
"""Rebuild the shortcuts in this folder (run on macOS).

Both ask for the label text and a length, then hand the two to a script on
standard input:

- "Print Label.shortcut" runs print-label.zsh on the Mac itself.
- "Print Label over SSH.shortcut" runs print-label-ssh.sh on another machine
  over SSH, so it also works on iPhone and iPad. It asks for the SSH host and
  user name when it is added.

Signing goes through Apple's servers, so it needs a network connection and
occasionally a retry.

    python3 shortcut/build.py                              # both
    python3 shortcut/build.py "Print Label over SSH.shortcut"
"""

import pathlib
import plistlib
import subprocess
import sys
import tempfile
import uuid

HERE = pathlib.Path(__file__).parent


def new_id() -> str:
    return str(uuid.uuid4()).upper()


def output_of(action_id: str, name: str) -> dict:
    return {"OutputUUID": action_id, "Type": "ActionOutput", "OutputName": name}


def run_locally(input_ref: dict) -> dict:
    return {
        "WFWorkflowActionIdentifier": "is.workflow.actions.runshellscript",
        "WFWorkflowActionParameters": {
            "UUID": new_id(),
            "Script": (HERE / "print-label.zsh").read_text(),
            "Shell": "/bin/zsh",
            "InputMode": "to stdin",
            "RunAsRoot": False,
            "Input": input_ref,
        },
    }


def run_over_ssh(input_ref: dict) -> dict:
    return {
        "WFWorkflowActionIdentifier": "is.workflow.actions.runsshscript",
        "WFWorkflowActionParameters": {
            "UUID": new_id(),
            "WFSSHHost": "",
            "WFSSHPort": "22",
            "WFSSHUser": "",
            "WFSSHAuthenticationType": "SSH Key",
            "WFSSHScript": (HERE / "print-label-ssh.sh").read_text(),
            "WFInput": input_ref,
        },
    }


SSH_ACTION_INDEX = 3
SSH_IMPORT_QUESTIONS = [
    {
        "ActionIndex": SSH_ACTION_INDEX,
        "Category": "Parameter",
        "ParameterKey": "WFSSHHost",
        "Text": "Host name or address of the machine the printer is attached to",
        "DefaultValue": "",
    },
    {
        "ActionIndex": SSH_ACTION_INDEX,
        "Category": "Parameter",
        "ParameterKey": "WFSSHUser",
        "Text": "User name on that machine",
        "DefaultValue": "",
    },
]


def workflow(run_action, import_questions=()) -> dict:
    ask_text, ask_length, combined = new_id(), new_id(), new_id()
    input_ref = {
        "Value": output_of(combined, "Text"),
        "WFSerializationType": "WFTextTokenAttachment",
    }
    return {
        "WFWorkflowClientVersion": "2607.0.3",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowIcon": {
            "WFWorkflowIconStartColor": 463140863,
            "WFWorkflowIconGlyphNumber": 59511,
        },
        "WFWorkflowImportQuestions": list(import_questions),
        "WFWorkflowTypes": [],
        "WFWorkflowInputContentItemClasses": [],
        "WFWorkflowHasShortcutInputVariables": False,
        "WFWorkflowActions": [
            {
                "WFWorkflowActionIdentifier": "is.workflow.actions.ask",
                "WFWorkflowActionParameters": {
                    "UUID": ask_text,
                    "WFAskActionPrompt": "Label text",
                    "WFInputType": "Text",
                    "CustomOutputName": "Label text",
                },
            },
            {
                "WFWorkflowActionIdentifier": "is.workflow.actions.ask",
                "WFWorkflowActionParameters": {
                    "UUID": ask_length,
                    "WFAskActionPrompt": "Length in mm (or auto)",
                    "WFInputType": "Text",
                    "WFAskActionDefaultAnswer": "auto",
                    "CustomOutputName": "Length",
                },
            },
            {
                # One block of text: the length on the first line, then the label text.
                "WFWorkflowActionIdentifier": "is.workflow.actions.gettext",
                "WFWorkflowActionParameters": {
                    "UUID": combined,
                    "WFTextActionText": {
                        "Value": {
                            "string": "\ufffc\n\ufffc",
                            "attachmentsByRange": {
                                "{0, 1}": output_of(ask_length, "Length"),
                                "{2, 1}": output_of(ask_text, "Label text"),
                            },
                        },
                        "WFSerializationType": "WFTextTokenString",
                    },
                },
            },
            run_action(input_ref),
        ],
    }


def build(name: str, wf: dict) -> None:
    output = HERE / name
    with tempfile.TemporaryDirectory() as tmp:
        unsigned = pathlib.Path(tmp) / "unsigned.shortcut"
        with open(unsigned, "wb") as f:
            plistlib.dump(wf, f, fmt=plistlib.FMT_BINARY)
        subprocess.run(
            ["shortcuts", "sign", "--mode", "anyone", "--input", str(unsigned),
             "--output", str(output)],
            check=True,
            stderr=subprocess.DEVNULL,
        )
    print(f"wrote {output}")


def main() -> None:
    targets = {
        "Print Label.shortcut": lambda: workflow(run_locally),
        "Print Label over SSH.shortcut": lambda: workflow(run_over_ssh, SSH_IMPORT_QUESTIONS),
    }
    wanted = sys.argv[1:] or list(targets)
    for name in wanted:
        if name not in targets:
            sys.exit(f"unknown shortcut {name!r}; choose from: {', '.join(targets)}")
        build(name, targets[name]())


if __name__ == "__main__":
    main()
