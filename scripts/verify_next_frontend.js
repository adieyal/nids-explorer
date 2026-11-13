async (page) => {
  page.setDefaultTimeout(8000);
  const base = "http://127.0.0.1:3000";
  const errors = [];
  const checks = [];
  const timings = [];
  const assert = (condition, message) => {
    if (!condition) throw new Error(message);
  };
  const onError = (error) => errors.push(error.message);
  page.on("pageerror", onError);
  const ready = async () => {
    await page.waitForFunction(
      () =>
        document.querySelector("main")?.getAttribute("aria-busy") === "false",
    );
    assert(
      (await page.locator('main [role="alert"]').count()) === 0,
      "Page must not show a response error",
    );
  };
  const open = async (path) => {
    await page.goto(base + path);
    await ready();
  };
  const storyWave = async (wave) => {
    await page.waitForFunction(
      (value) =>
        document.querySelector("[data-household-story]")?.dataset.wave ===
        String(value),
      wave,
    );
  };

  await page.setViewportSize({ width: 1440, height: 1000 });
  await open("/?wave=2");
  // Filters are chips in the sidebar that write repeated f= parameters.
  const sidebar = page.locator("#shell-sidebar");
  const filtersInUrl = (url) => url.searchParams.getAll("f");
  const addFilter = async (search, concept) => {
    await sidebar.getByRole("button", { name: "Add filter", exact: true }).click();
    await sidebar.getByRole("searchbox", { name: "Search concepts" }).fill(search);
    await sidebar.getByRole("button", { name: concept }).click();
  };
  await addFilter("age", /^Age\b/);
  await sidebar.getByRole("spinbutton", { name: "Minimum", exact: true }).fill("20");
  await sidebar.getByRole("spinbutton", { name: "Maximum", exact: true }).fill("30");
  await page.waitForURL((url) => filtersInUrl(url).includes("age:20..30"));
  await ready();
  await sidebar.getByRole("button", { name: "Done", exact: true }).click();
  await addFilter("gender", /^Gender\b/);
  await sidebar.getByRole("checkbox", { name: "Male", exact: true }).check();
  await page.waitForURL((url) => filtersInUrl(url).includes("gender:male"));
  await ready();
  await sidebar.getByRole("button", { name: "Done", exact: true }).click();
  const expected = await page.request.get(
    base + "/api/?wave=2&f=age%3A20..30&f=gender%3Amale",
    { headers: { Accept: "application/json" } },
  );
  const summary = (await expected.json()).data.summary;
  const selected = Number(
    (await sidebar.getByText(/^[\d\s]+ people$/).innerText()).replace(
      /\D/g,
      "",
    ),
  );
  assert(selected === summary.total, "Overview filter count must match Python");
  await page
    .getByRole("combobox", { name: "Sort people", exact: true })
    .selectOption("age");
  await page.waitForURL(/sort=age/);
  await ready();
  const ages = await page.locator("tbody tr td:nth-child(2)").allTextContents();
  assert(
    ages
      .slice(0, 5)
      .every(
        (age, index, array) =>
          !index || Number(array[index - 1]) >= Number(age),
      ),
    "Person sorting must update",
  );
  await page.getByRole("link", { name: "Clear filters", exact: true }).click();
  await page.waitForURL((url) => !url.searchParams.has("f"));
  await ready();
  assert(
    (await sidebar.getByRole("list", { name: "Filters" }).count()) === 0,
    "Clear filters must remove every filter chip",
  );
  await addFilter("age", /^Age\b/);
  await sidebar.getByRole("spinbutton", { name: "Minimum", exact: true }).fill("50");
  await sidebar.getByRole("spinbutton", { name: "Maximum", exact: true }).fill("30");
  await page.waitForURL((url) => filtersInUrl(url).includes("age:50..30"));
  await page.waitForSelector('main [role="alert"]');
  assert(
    (await sidebar
      .getByRole("spinbutton", { name: "Minimum", exact: true })
      .count()) === 1,
    "Invalid filters must preserve editable controls",
  );
  await sidebar
    .getByRole("spinbutton", { name: "Minimum", exact: true })
    .fill("20");
  await page.waitForURL((url) => filtersInUrl(url).includes("age:20..30"));
  await ready();
  checks.push(
    "automatic filters, Python count parity, sorting, reset and invalid-range recovery",
  );

  // The percentile card is the timeline's detail panel for the selected cell.
  await open("/people/720561?wave=2&domain=finances&cell=household_income");
  assert(
    (await page.locator("#timeline table tbody tr").count()) > 2,
    "Person timeline must render",
  );
  assert(
    (await page.locator(".indicator-card").count()) > 0,
    "Person indicators must render",
  );
  await page
    .getByRole("navigation", { name: "Indicator domains" })
    .getByRole("link", { name: "Family and household" })
    .click();
  await page.waitForURL(/domain=family/);
  await ready();
  assert(
    (await page.locator("main").innerText()).includes("Recorded parents"),
    "Family domain must expose parent links",
  );
  checks.push("person timeline and domain comparisons");

  await open(
    "/people/720561/households?wave=2&residents=0&domain=finances&from_household=411224&from_wave=4&from_residents=1&hhid=218183",
  );
  await page.waitForLoadState("networkidle");
  const requests = [];
  const record = (request) => requests.push(request.url());
  page.on("request", record);
  await page.evaluate(
    () =>
      (window.originalFamilyPerson = document.querySelector(
        "#family-person-720561",
      )),
  );
  for (const wave of [3, 4, 2]) {
    const start = Date.now();
    await page
      .getByRole("navigation", { name: "Household snapshot wave" })
      .getByRole("link", { name: `Wave ${wave}`, exact: true })
      .click();
    await storyWave(wave);
    timings.push({ wave, clickToUpdateMs: Date.now() - start });
  }
  assert(
    await page.evaluate(
      () =>
        window.originalFamilyPerson ===
        document.querySelector("#family-person-720561"),
    ),
    "Common family card DOM must persist",
  );
  for (const [key, wave] of [
    ["ArrowRight", 3],
    ["ArrowLeft", 2],
  ]) {
    await page.keyboard.press(key);
    await storyWave(wave);
  }
  await page.goBack();
  await storyWave(3);
  assert(
    (await page.locator("#lookup-hint").textContent()).includes("wave 3"),
    "Lookup must follow the current local wave",
  );
  assert(
    new URL(
      await page
        .getByRole("navigation", { name: "Main navigation" })
        .getByRole("link", { name: "Overview", exact: true })
        .getAttribute("href"),
      base,
    ).searchParams.get("wave") === "3",
    "Header navigation must use current wave",
  );
  await page
    .getByRole("navigation", { name: "Family roster view" })
    .getByRole("link", { name: "Residents only", exact: true })
    .click();
  await page.waitForFunction(
    () => new URLSearchParams(location.search).get("residents") === "1",
  );
  await page.waitForLoadState("networkidle");
  page.off("request", record);
  assert(
    requests.length === 0,
    "Wave/buttons/keyboard/history/residency must make zero network requests: " +
      requests.join(", "),
  );
  assert(
    (await page.locator(".household-changes").innerText()).includes(
      "links added",
    ),
    "Relationship changes must be counted",
  );
  await page.getByText("See what changed", { exact: true }).click();
  assert(
    (await page.locator(".household-changes a").count()) > 0,
    "Changed people must link to history",
  );
  checks.push(
    "zero-request wave/residency navigation, persistent cards, history, header wave and change details",
  );

  await open("/people/316891/households?wave=1");
  assert(
    (await page.locator(".family-diagram svg").count()) === 0,
    "Ambiguous association must require choice",
  );
  await page.locator('a.household-history-choice[href*="hhid=106744"]').click();
  await page.waitForFunction(()=>document.querySelector('[data-household-story]')?.dataset.hhid==='106744');
  assert(
    (await page.locator("[data-household-story]").getAttribute("data-hhid")) ===
      "106744",
    "Explicit nonresident household must be shown",
  );
  await page.keyboard.press("ArrowRight");
  await storyWave(2);
  assert(
    (await page.locator("[data-household-story]").getAttribute("data-hhid")) ===
      "",
    "Ambiguous next wave must not assume a household",
  );
  await page.locator('a.household-history-choice[href*="hhid=212638"]').click();
  await page.waitForFunction(()=>document.querySelector('[data-household-story]')?.dataset.hhid==='212638');
  await page.keyboard.press("ArrowLeft");
  await storyWave(1);
  assert(
    (await page.locator("[data-household-story]").getAttribute("data-hhid")) ===
      "106744",
    "Remember the wave-specific household choice",
  );
  checks.push("ambiguous and remembered household associations");

  await open("/people/600000/households?wave=4");
  await page.keyboard.press("ArrowLeft");
  await storyWave(3);
  assert(
    (await page.locator(".family-diagram svg").count()) === 0,
    "Missing wave must not carry a graph forward",
  );
  assert(
    (await page.locator(".household-changes").innerText()).includes("wave 3"),
    "Gap status must refer to the current wave",
  );
  checks.push("missing-wave graph and status");

  await open(
    "/people/316891?wave=1&module=household_membership&roster_hhid=106744",
  );
  assert(
    (await page
      .getByRole("combobox", { name: "Roster household", exact: true })
      .locator("option")
      .count()) === 2,
    "Multi-association roster inspection needs a household chooser",
  );
  await page
    .locator("#timeline thead")
    .getByRole("link", { name: "Wave 2", exact: true })
    .click();
  await page.waitForURL(/wave=2/);
  await ready();
  assert(
    new URL(page.url()).searchParams.get("roster_hhid") === null,
    "Wave changes must clear prior-wave roster household",
  );
  assert(
    (await page.locator(".source-section tbody tr").count()) > 0,
    "Same-wave roster fields must remain available",
  );
  checks.push("same-wave roster source selection");

  await open("/households/2/218183?residents=0");
  assert(
    (await page.locator("g[data-person-id]").count()) > 0,
    "Household graph must render",
  );
  assert(
    (await page.locator(".transition-grid article").count()) > 0,
    "Resident-overlap continuity must render",
  );
  checks.push("household roster and continuity");

  // Cohort over time: Flows by default, rendered on the server. Legacy filter
  // parameters still translate to the baseline cohort.
  await open("/cohort?wave=2&age_min=20&age_max=30&gender=1");
  assert(
    (await page.locator("main svg[aria-label^='Flows from wave']").count()) === 3,
    "Cohort flows must render between the four waves",
  );
  const bars = await page
    .locator("main [role=group][aria-label^='Wave ']")
    .evaluateAll((groups) =>
      groups.map((group) => {
        const segments = Array.from(group.querySelectorAll("a"));
        return {
          height: group.getBoundingClientRect().height,
          counts: segments.map((a) =>
            Number(/: ([\d\u00a0]+) \(/.exec(a.getAttribute("aria-label"))[1].replace(/\D/g, "")),
          ),
          heights: segments.map((a) => a.getBoundingClientRect().height),
        };
      }),
    );
  assert(
    bars.length === 4 &&
      bars.every(({ counts, heights }) => {
        const scale = heights[0] / counts[0];
        return counts.every((n, i) => n * scale < 1.5 || Math.abs(heights[i] - n * scale) < 1.5);
      }),
    "Flow bar segments must be proportional to their counts",
  );
  await page.locator("main svg[aria-label='Flows from wave 2 to wave 3'] a").first().click();
  await page.waitForURL((url) => url.searchParams.getAll("at").length === 2);
  await ready();
  const recordPid = (
    await page.locator("section[aria-labelledby=trajectory-people] ol a").first().innerText()
  ).replace(/\D/g, "");
  assert(recordPid.length > 0, "Selecting a flow must list its people");
  await page.getByRole("link", { name: "Matrix", exact: true }).click();
  await page.waitForURL(/view=matrix/);
  await ready();
  assert(
    (await page.locator("main table td a[href*='at=']").count()) > 0,
    "Matrix cells must link to their people",
  );
  await open("/cohort?wave=2&f=age:13..19&f=employment_status:employed&view=dots");
  assert(
    (await page.locator("main canvas").count()) === 1,
    "The Individuals view must draw a small cohort",
  );
  const teen = (
    await page.request.get(
      base + "/api/trajectories/people?wave=2&f=age:13..19&f=employment_status:employed&at=2:employed",
    ).then((response) => response.json())
  ).people[0][0];
  await page.getByRole("textbox", { name: "Trace person ID", exact: true }).fill(String(teen));
  await page.getByRole("button", { name: "Trace", exact: true }).click();
  assert(
    (await page.locator("main [role=status]").first().innerText()).includes("share this path"),
    "Tracing a person must name their path group",
  );
  checks.push(
    "cohort flows, proportional segments, flow and matrix people selection, individuals and tracing",
  );

  await open("/variables");
  await page
    .getByRole("combobox", { name: "Search names and definitions", exact: true })
    .fill("income");
  await page.waitForURL(/q=income/);
  await ready();
  assert(
    (await page
      .getByRole("table", { name: "Matching variables" })
      .locator("tbody tr")
      .count()) > 0,
    "Variable search must update automatically",
  );
  const csv = await page.request.get(
    base + "/api/export.csv?wave=2&age_min=20&age_max=30&gender=1",
  );
  assert(
    csv.ok() && (await csv.text()).includes("age_years"),
    "CSV proxy must return actual export",
  );
  checks.push("automatic variable search and CSV download");

  // The cohort in scope is the URL's cohort= (ADR 0010): the rail's select
  // writes it, a reload keeps it, and clearing it shows the entire dataset.
  await open("/saved-cohorts");
  assert(new URL(page.url()).pathname === "/cohorts", "/saved-cohorts must redirect to /cohorts");
  const { cohorts } = await (await page.request.get(base + "/api/cohorts")).json();
  const usable = cohorts.find((cohort) => cohort.status === "ok");
  if (usable) {
    await open("/?wave=2");
    const selector = page.getByRole("combobox", { name: "Cohort", exact: true });
    await selector.selectOption(usable.id);
    await page.waitForURL((url) => url.searchParams.get("cohort") === usable.id);
    await ready();
    const scoped = await (
      await page.request.get(base + `/api/?wave=2&cohort=${usable.id}`, {
        headers: { Accept: "application/json" },
      })
    ).json();
    const shown = Number(
      (await sidebar.getByText(/^[\d\s]+ people$/).innerText()).replace(/\D/g, ""),
    );
    assert(shown === scoped.data.summary.total, "Cohort scope count must match Python");
    await page.reload();
    await ready();
    assert(
      (await page.getByRole("combobox", { name: "Cohort", exact: true }).inputValue()) === usable.id,
      "The cohort in scope must survive a reload through the URL",
    );
    // Every internal link carries the scope: walk the shell's navigation, a
    // concept and its breadcrumb, and come back to the overview.
    const nav = page.getByRole("navigation", { name: "Main navigation" });
    const follow = async (link, path) => {
      await link.click();
      await page.waitForURL((url) => url.pathname === path);
      await ready();
      assert(
        new URL(page.url()).searchParams.get("cohort") === usable.id,
        `The cohort in scope must survive the link to ${path}`,
      );
    };
    await follow(nav.getByRole("link", { name: "Variables" }), "/variables");
    await follow(nav.getByRole("link", { name: "Concepts" }), "/concepts");
    const concept = page.locator("main tbody th a").first();
    const conceptPath = new URL(await concept.getAttribute("href"), base).pathname;
    await follow(concept, conceptPath);
    await follow(page.getByRole("navigation", { name: /breadcrumb/i }).getByRole("link", { name: "Concepts" }), "/concepts");
    await follow(nav.getByRole("link", { name: "Cohorts", exact: true }), "/cohort");
    await follow(nav.getByRole("link", { name: "Overview" }), "/");
    assert(
      (await page.getByRole("combobox", { name: "Cohort", exact: true }).inputValue()) === usable.id,
      "The rail must show the cohort in scope after navigating",
    );
    await page.getByRole("combobox", { name: "Cohort", exact: true }).selectOption("");
    await page.waitForURL((url) => !url.searchParams.has("cohort"));
    await ready();
    checks.push("cohort scope in the URL: select, reload, navigate and clear");
  }

  await page.setViewportSize({ width: 390, height: 844 });
  await open("/people/720561/households?wave=2&residents=0");
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth === innerWidth,
    ),
    "Mobile page must not overflow",
  );
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.keyboard.press("ArrowRight");
  await storyWave(3);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  checks.push("390px mobile layout and reduced motion");
  page.off("pageerror", onError);
  assert(errors.length === 0, errors.join("\n"));
  return { status: "PASS", checks, timings, errors };
}
