import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  Breadcrumbs,
  Button,
  Checkbox,
  Chip,
  Field,
  PageHeader,
  Panel,
  Select,
  TextInput,
} from "./index";

const html = (node: React.ReactNode) => renderToStaticMarkup(node);

describe("Breadcrumbs", () => {
  it("marks only the last item as the current page", () => {
    const out = html(
      <Breadcrumbs
        items={[
          { label: "Overview", href: "/" },
          { label: "Person 314585", href: "/people/314585" },
          { label: "Households" },
        ]}
      />,
    );
    expect(out).toContain('aria-label="Breadcrumb"');
    expect(out.match(/aria-current="page"/g)).toHaveLength(1);
    expect(out).toMatch(/<span[^>]*aria-current="page"[^>]*>Households<\/span>/);
    expect(out).toContain('href="/people/314585"');
  });

  it("keeps a link on the current page when it has an href", () => {
    const out = html(
      <Breadcrumbs
        items={[
          { label: "Concepts", href: "/concepts" },
          { label: "Marital status", href: "/concepts/marital_status" },
        ]}
      />,
    );
    expect(out).toMatch(
      /<a[^>]*href="\/concepts\/marital_status"[^>]*aria-current="page"|<a[^>]*aria-current="page"[^>]*href="\/concepts\/marital_status"/,
    );
  });

  it("renders nothing for no items", () => {
    expect(html(<Breadcrumbs items={[]} />)).toBe("");
  });
});

describe("Field", () => {
  it("wires the label, hint and error to the control", () => {
    const out = html(
      <Field label="Viewed wave" hint="Counts follow this wave" error="Pick a wave">
        <Select>
          <option>1</option>
        </Select>
      </Field>,
    );
    const id = out.match(/<select[^>]*\sid="([^"]+)"/)?.[1];
    expect(id).toBeTruthy();
    expect(out).toContain(`<label for="${id}"`);
    expect(out).toContain(`aria-describedby="${id}-hint ${id}-error"`);
    expect(out).toContain(`id="${id}-hint"`);
    expect(out).toContain(`id="${id}-error"`);
    expect(out).toContain('aria-invalid="true"');
  });

  it("keeps the control's own id and describedby", () => {
    const out = html(
      <Field label="Search" hint="Name or key">
        <TextInput id="q" aria-describedby="extra" />
      </Field>,
    );
    expect(out).toContain('<label for="q"');
    expect(out).toContain('aria-describedby="extra q-hint"');
    expect(out).not.toContain("aria-invalid");
  });
});

describe("other layout primitives", () => {
  it("Button renders a button by default and a link with href", () => {
    expect(html(<Button>Save</Button>)).toMatch(/^<button type="button"/);
    expect(html(<Button href="/cohort">Follow</Button>)).toMatch(
      /^<a[^>]*href="\/cohort"/,
    );
    const pending = html(<Button pending>Save</Button>);
    expect(pending).toContain("disabled");
    expect(pending).toContain('aria-busy="true"');
  });

  it("PageHeader has one h1 and the breadcrumb", () => {
    const out = html(
      <PageHeader
        title="Person 314585"
        description="Female · 58 in wave 4"
        breadcrumbs={[{ label: "Overview", href: "/" }, { label: "Person 314585" }]}
        actions={<Button>Households across waves</Button>}
      />,
    );
    expect(out.match(/<h1/g)).toHaveLength(1);
    expect(out).toContain('aria-label="Breadcrumb"');
  });

  it("Panel labels a section by its title", () => {
    const out = html(<Panel title="Age">x</Panel>);
    const id = out.match(/<h2[^>]*\sid="([^"]+)"/)?.[1];
    expect(out).toContain(`aria-labelledby="${id}"`);
    expect(html(<Panel as="div">x</Panel>)).toMatch(/^<div/);
  });

  it("Checkbox is a labelled checkbox with its description", () => {
    const out = html(
      <Checkbox label="Hide unrecorded" description="Fields with no value" defaultChecked />,
    );
    expect(out).toContain('type="checkbox"');
    const id = out.match(/<input[^>]*\sid="([^"]+)"/)?.[1];
    expect(out).toContain(`for="${id}"`);
    expect(out).toContain(`aria-describedby="${id}-description"`);
  });

  it("Chip names its remove control", () => {
    const out = html(<Chip label="Age 13–19" removeHref="/?f=" />);
    expect(out).toContain('aria-label="Remove Age 13–19"');
    expect(html(<Chip label="Employed" />)).not.toContain("Remove");
  });
});
