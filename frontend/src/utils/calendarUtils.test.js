// Run from frontend/:  npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { buildAllEvents, parseMeetingTimesStr } from "./calendarUtils.js";

const cases = [
  ["Mon/Wed 11:00-12:20pm", [1, 3], 11, 0, 12, 20],
  ["Tue/Thu 11:30-1:20pm", [2, 4], 11, 30, 13, 20],
  ["Fri 10:00-1:50pm", [5], 10, 0, 13, 50],
  ["Mon/Wed 12:00-1:20pm", [1, 3], 12, 0, 13, 20],
  ["Tue/Thu 2:00-3:20pm", [2, 4], 14, 0, 15, 20],
  ["Mon/Wed/Fri 10:00-10:50am", [1, 3, 5], 10, 0, 10, 50],
  ["Mon 11:00am-12:20pm", [1], 11, 0, 12, 20],
  ["Mon/Wed 14:00-15:20", [1, 3], 14, 0, 15, 20],
];

for (const [text, days, startHour, startMin, endHour, endMin] of cases) {
  test(text, () => {
    assert.deepEqual(parseMeetingTimesStr(text), { days, startHour, startMin, endHour, endMin });
  });
}

test("a class with a lecture and a discussion gets both on the calendar", () => {
  const cls = { id: 1, name: "BISC 196", meeting_times: "Mon/Wed 12:00-1:50pm; Fri 9:00-9:50am" };
  const events = buildAllEvents([cls], [], [], { 1: {} });
  const slots = new Set(events.map((e) => `${e.start.getDay()} ${e.start.getHours()}-${e.end.getHours()}`));
  assert.deepEqual([...slots].sort(), ["1 12-13", "3 12-13", "5 9-9"]);
  assert.equal(new Set(events.map((e) => e.id)).size, events.length);
});
