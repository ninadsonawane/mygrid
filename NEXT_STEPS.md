# Prompt for GPT-6.2 Astra — simplify the mygrid explorer

Implement the following follow-up in `ninadsonawane/mygrid` on top of the current repository. Read `README.md` for setup. The target is `/research`. Look at `frontend/research.html`, `frontend/static/network-camera.js`, `frontend/static/network-diagram.js` and the existing research API first. Use the archived case300×2 data for visual verification when available.

## Page layout

- Keep the top controls to four selectors: **Network**, **Frozen model**, **Inspect bus** and **Diagram**. Remove the V1/B:9001, V1/A:238, V2/A:137 and GENCO/A:231 shortcut buttons. Those were presets that picked a model and a bus. The selectors cover the same actions.
- Below the controls, keep the whole-network results table, paired diagrams, Bus comparison and Generator capability, in that order. Remove standalone Q budget and incident-branch tables, duplicate diagram statistic cards, download controls and explanatory/provenance panels from the main explorer. Keep component-specific facts in the click inspector. Preserve the existing numerical data and API for other consumers.

## Diagrams

- Start with quiet topology and device symbols. Hide numerical labels, hover stats and inspectors until a bus, generator, load or branch is clicked or activated by keyboard. Show details for the same selected component in ACOPF and the current model at once. Provide an easy way to clear the selection. The bus dropdown may set the camera target on initial load without opening details.
- Bus details should show V, angle, generation, demand and signed P/Q mismatch. Generator and load details should show P, Q, and their connected bus terminal V and angle, with generator capability limits. Branch details should show actual rating, both-end P/Q flows, and loading when rated. Keep absent ratings marked **Unrated** and preserve distinct parallel circuits.
- Make linked wheel/trackpad zoom and drag panning smoother. Preserve the cursor anchor and shared camera. Coalesce events into animation frames, keep the scene stable during gestures, and avoid rerendering every element per wheel tick. Keep symbol sizes readable at high magnification. The current 6,400% limit is sufficient. Keep zoom buttons, fit network and focus selected bus.
- Add a true fullscreen action for the comparison with the browser Fullscreen API and an exit control. Keep an expanded in-page view as fallback. The two diagrams should remain usable side by side on a wide screen and on a narrow screen.

## Tables

- **Bus comparison:** pair ACOPF and the selected model for every state-dependent field shown, including Vm, angle, generation P/Q, and signed rP/rQ. Show shared demand and voltage limits once if useful. Use matching bus IDs and explicit units. Keep lookup by bus through the main selector.
- **Generator capability:** pair ACOPF and the selected model for Pg, Qg, terminal V/angle, P/Q excess and headroom for the same generator row. Show shared capability intervals once. Keep limit violations visibly distinct from imbalance. Update the model columns and diagram inspector when the model selector changes.

## Verify

- Run the Python and camera tests in `README.md`. Test both networks, every available model, both diagram modes and the empty-data state. Check the selected model's column headers and values after switching models.
- In a browser, check that a fresh page shows the four selectors and the requested sections, that pan/zoom keeps both diagrams aligned, that fullscreen opens/exits, that stats appear only on activation, and that both 600 MVA ties can be inspected individually in case300×2. Check a viewport wide enough for side-by-side comparison.
- Summarize the changes and checks. Use the existing saved ACOPF and frozen results. This follow-up is a UI task.
