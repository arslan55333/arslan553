# LeadEngine form filler (Chrome)

Fills the "add your business" forms of directories with the details from **LeadEngine → Citation Builder**.

Install it once: Chrome → `chrome://extensions` → switch on **Developer mode** → **Load unpacked** → choose this folder → pin the icon.

- LeadEngine must be running (`start.bat`). The filler only talks to `127.0.0.1` / `localhost` on this computer.
- It fills boxes and marks them: green = filled, orange = you have to do it. It never presses a button, never types a
  password and never touches a robot check.
- It reads a page only when you click its icon there.
- Another port than 8765? Change it at the bottom of the filler's window.
