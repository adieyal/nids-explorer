// Import boundaries from docs/ARCHITECTURE.md (Frontend › Rules):
//   app/      imports features/*/index, ui/ and lib/
//   features/ imports ui/, lib/ and other features' index only
//   ui/       imports nothing from features/
//   lib/      imports nothing from features/, app/ or components/
//   app/**/page.tsx and layout.tsx are Server Components: no "use client"
// Cross-feature imports go through the "@/features/<name>" alias; relative
// imports stay inside one feature.
import tseslint from "typescript-eslint";

const featureInternals = {
  group: [
    "@/features/*/*",
    "!@/features/*/index",
    "**/features/*/*",
    "!**/features/*/index",
  ],
  message: "Import a feature through its public index only.",
};

// Legacy exemption: components/ predates the feature layout. Routes may import
// these modules until a later phase moves each one into features/ or ui/;
// delete its line here when it moves. Nothing new joins this list.
const legacyComponents = [
  "@/components/explorer",
  "@/components/overview",
  "@/components/cohort",
  "@/components/person",
  "@/components/households",
  "@/components/variables",
  "@/components/ui",
];

// Local rule (no plugin package): route files are Server Components, so a
// "use client" directive in app/**/page.tsx or layout.tsx is an error. Move the
// interactive part into a client leaf component and import it.
const noUseClientInRoutes = {
  meta: {
    type: "problem",
    schema: [],
    messages: {
      forbidden:
        'Route files are Server Components: remove "use client" and move the interactive part into a client leaf component.',
    },
  },
  create(context) {
    return {
      Program(program) {
        for (const statement of program.body) {
          if (
            statement.type === "ExpressionStatement" &&
            statement.directive === "use client"
          ) {
            context.report({ node: statement, messageId: "forbidden" });
          }
        }
      },
    };
  },
};

// Legacy exemption: these route files still render a client component tree
// directly and keep their "use client" directive. Each moves to a Server
// Component page with client leaves in a later phase; delete its line here when
// it does. Nothing new joins this list. "[" and "]" are escaped because the
// entries are globs.
const legacyClientRoutes = [
  "app/page.tsx", // overview
  "app/cohort/page.tsx",
  "app/people/\\[pid\\]/page.tsx",
  "app/people/\\[pid\\]/households/page.tsx",
  "app/households/\\[wave\\]/\\[hhid\\]/page.tsx",
  "app/variables/page.tsx",
  "app/saved-cohorts/page.tsx",
];

export default tseslint.config(
  { ignores: [".next/**", "node_modules/**", "next-env.d.ts"] },
  {
    files: ["**/*.{ts,tsx,mts,mjs}"],
    extends: [tseslint.configs.base],
  },
  {
    files: ["app/**/page.tsx", "app/**/layout.tsx"],
    plugins: { local: { rules: { "no-use-client": noUseClientInRoutes } } },
    rules: { "local/no-use-client": "error" },
  },
  {
    files: legacyClientRoutes,
    rules: { "local/no-use-client": "off" },
  },
  {
    files: ["app/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            featureInternals,
            {
              group: [
                "@/components/*",
                "**/components/*",
                ...legacyComponents.map((module) => "!" + module),
              ],
              message:
                "Routes import features, ui and lib. components/ is legacy; only the listed exemptions in eslint.config.mjs may be imported.",
            },
          ],
        },
      ],
    },
  },
  {
    files: ["features/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            featureInternals,
            {
              // A feature's own components/ folder stays importable; only the
              // root components/ (two or more levels up) is legacy.
              group: [
                "@/app/*",
                "**/app/*",
                "@/components/*",
                "../../**/components/*",
              ],
              message:
                "Features import ui, lib and other features' index only.",
            },
          ],
        },
      ],
    },
  },
  {
    files: ["ui/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["@/features/*", "**/features/*", "@/app/*", "**/app/*"],
              message: "ui/ imports nothing from features or routes.",
            },
          ],
        },
      ],
    },
  },
  {
    files: ["lib/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: [
                "@/features",
                "@/features/**",
                "@/app",
                "@/app/**",
                "@/components",
                "@/components/**",
                "**/features",
                "**/features/**",
                "**/app",
                "**/app/**",
                "**/components",
                "**/components/**",
              ],
              message: "lib/ imports nothing from features, routes or components.",
            },
          ],
        },
      ],
    },
  },
);
