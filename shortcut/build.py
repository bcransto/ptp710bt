#!/usr/bin/env python3
"""Rebuild "Print Label.shortcut" from print-label.zsh (macOS only).

The shortcut asks for the label text and a length, then runs print-label.zsh
with both on standard input. Signing goes through Apple's servers, so it
needs a network connection and occasionally a retry.

    python3 shortcut/build.py
"""

import pathlib
import plistlib
import subprocess
import tempfile
import uuid

HERE = pathlib.Path(__file__).parent
OUTPUT = HERE / "Print Label.shortcut"


def new_id() -> str:
    return str(uuid.uuid4()).upper()


def output_of(action_id: str, name: str) -> dict:
    return {"OutputUUID": action_id, "Type": "ActionOutput", "OutputName": name}


def workflow() -> dict:
    ask_text, ask_length, combined = new_id(), new_id(), new_id()
    return {
        "WFWorkflowClientVersion": "2607.0.3",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowIcon": {
            "WFWorkflowIconStartColor": 463140863,
            "WFWorkflowIconGlyphNumber": 59511,
        },
        "WFWorkflowImportQuestions": [],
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
            {
                "WFWorkflowActionIdentifier": "is.workflow.actions.runshellscript",
                "WFWorkflowActionParameters": {
                    "UUID": new_id(),
                    "Script": (HERE / "print-label.zsh").read_text(),
                    "Shell": "/bin/zsh",
                    "InputMode": "to stdin",
                    "RunAsRoot": False,
                    "Input": {
                        "Value": output_of(combined, "Text"),
                        "WFSerializationType": "WFTextTokenAttachment",
                    },
                },
            },
        ],
    }


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        unsigned = pathlib.Path(tmp) / "unsigned.shortcut"
        with open(unsigned, "wb") as f:
            plistlib.dump(workflow(), f, fmt=plistlib.FMT_BINARY)
        subprocess.run(
            ["shortcuts", "sign", "--mode", "anyone", "--input", str(unsigned),
             "--output", str(OUTPUT)],
            check=True,
            stderr=subprocess.DEVNULL,
        )
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
