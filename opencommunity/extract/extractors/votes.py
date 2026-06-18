"""
extract/extractors/votes.py
---------------------------
VoteExtractor: extracts motion/vote records from minutes text.

Handles four common formats:
  1. Michigan township: "IT WAS MOVED BY JONES and seconded by SMITH…"
  2. Generic Robert's Rules: "Motion by Smith, seconded by Jones. Yeas: 5, Nays: 0."
  3. Roll-call (NYC/LA style): "AFFIRMATIVE: X, Y, Z  NEGATIVE: A, B"
  4. Simple count: "approved 7-1" or "passed unanimously"

Subclass and override individual _extract_* methods to handle other formats.
"""
from __future__ import annotations

import re


class VoteExtractor:
    def extract(self, text: str) -> list[dict]:
        """Return up to 20 vote records found in the text."""
        votes = self._extract_moved_by(text)
        if not votes:
            votes = self._extract_motion_by(text)
        if not votes:
            votes = self._extract_roll_call(text)
        if not votes:
            votes = self._extract_count(text)
        return votes[:20]

    # ── Format 1: Michigan township "IT WAS MOVED BY [NAME]" ─────────────────
    _MOVED_RE = re.compile(
        r"IT\s+WAS\s+MOVED\s+BY\s+([A-Z][A-Z\s]+?)(?:\s+and\s+seconded\s+by\s+([A-Z][A-Z\s]+?))?"
        r"(?=\s+(?:that|to|the|\.))",
        re.IGNORECASE,
    )
    _YES_NO_RE = re.compile(
        r"YES[:\s]+([^.]+?)\.\s*NO[:\s]+([^.]+?)\."
        r"(?:\s*ABSENT[:\s]+[^.]+?\.)?"
        r"\s*(MOTION\s+(?:CARRIED|DENIED|FAILED|TABLED)|APPROVED|UNANIMOUS)",
        re.IGNORECASE,
    )

    def _extract_moved_by(self, text: str) -> list[dict]:
        votes = []
        for m in self._MOVED_RE.finditer(text):
            mover = m.group(1).strip().title()
            seconder = m.group(2).strip().title() if m.group(2) else None
            context = text[m.start():m.start() + 600]
            yn = self._YES_NO_RE.search(context)
            yeas_str = nays_str = result = None
            if yn:
                yeas_str = yn.group(1).strip()
                nays_str = yn.group(2).strip()
                result = yn.group(3).strip().upper() if yn.group(3) else None
                yes_names = [n.strip() for n in re.split(r"[,&]|\sand\s", yeas_str) if n.strip()]
                no_names  = [n.strip() for n in re.split(r"[,&]|\sand\s", nays_str) if n.strip()]
                yeas = len(yes_names) if yes_names and yes_names[0].upper() != "NONE" else 0
                nays = len(no_names)  if no_names  and no_names[0].upper()  != "NONE" else 0
            else:
                yeas = nays = None
            if mover:
                votes.append({"mover": mover, "seconder": seconder,
                              "yeas": yeas, "nays": nays, "result": result})
        return votes

    # ── Format 2: Generic Robert's Rules "Motion by X, seconded by Y" ────────
    _MOTION_RE = re.compile(
        r"[Mm]otion\s+(?:by|made by|from)\s+"
        r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)"
        r"(?:[,;\s]+seconded\s+by\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))?"
        r"[^.]{0,300}?"
        r"(?:[Yy]ea[s]?[:\s]+(\d+)[,;\s]*[Nn]ay[s]?[:\s]+(\d+))?"
        r"[^.]{0,100}?"
        r"(CARRIED|APPROVED|DENIED|FAILED|TABLED|UNANIMOUS|carried|approved)?",
        re.DOTALL,
    )

    def _extract_motion_by(self, text: str) -> list[dict]:
        votes = []
        for m in self._MOTION_RE.finditer(text):
            mover = m.group(1)
            if not mover:
                continue
            votes.append({
                "mover": mover,
                "seconder": m.group(2),
                "yeas": int(m.group(3)) if m.group(3) else None,
                "nays": int(m.group(4)) if m.group(4) else None,
                "result": (m.group(5) or "").upper() or None,
            })
        return votes

    # ── Format 3: Roll-call "AFFIRMATIVE: X, Y  NEGATIVE: A" ─────────────────
    # Used by NYC Council, LA City Council, Chicago, and most large cities.
    _ROLLCALL_RE = re.compile(
        r"(?:AFFIRMATIVE|AYES?)[:\s]+([^\n;]+?)(?:[;\n]|$)"
        r".*?"
        r"(?:NEGATIVE|NAYS?)[:\s]+([^\n;]*?)(?:[;\n]|$)",
        re.IGNORECASE | re.DOTALL,
    )

    def _extract_roll_call(self, text: str) -> list[dict]:
        votes = []
        for m in self._ROLLCALL_RE.finditer(text):
            ayes_str = m.group(1).strip()
            nays_str = (m.group(2) or "").strip()
            ayes = [n.strip() for n in re.split(r"[,;]", ayes_str)
                    if n.strip() and len(n.strip()) > 2]
            nays = [n.strip() for n in re.split(r"[,;]", nays_str)
                    if n.strip() and len(n.strip()) > 2]
            yea_count = len(ayes)
            nay_count = len(nays) if nays and nays[0].upper() not in ("NONE", "0") else 0
            if yea_count == 0:
                continue
            result = "CARRIED" if yea_count > nay_count else ("FAILED" if nay_count > yea_count else None)
            votes.append({
                "mover": None, "seconder": None,
                "yeas": yea_count, "nays": nay_count,
                "result": result,
                "yes_members": ayes[:15],
                "no_members": nays[:15],
            })
        return votes

    # ── Format 4: Simple count "approved 7-1" / "passed unanimously" ─────────
    _COUNT_RE = re.compile(
        r"(?:vote|voted|approved|passed|carried|adopted|failed|denied)"
        r"[^.]{0,40}?"
        r"(\d+)\s*[-–to]\s*(\d+)"
        r"|(?:unanimous(?:ly)?(?:\s+approved|\s+carried)?)",
        re.IGNORECASE,
    )

    def _extract_count(self, text: str) -> list[dict]:
        votes = []
        for m in self._COUNT_RE.finditer(text):
            if m.group(1):
                yeas, nays = int(m.group(1)), int(m.group(2))
                result = "CARRIED" if yeas > nays else "FAILED"
            else:
                yeas, nays, result = None, 0, "UNANIMOUS"
            votes.append({"mover": None, "seconder": None,
                          "yeas": yeas, "nays": nays, "result": result})
        return votes
