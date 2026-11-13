// Import boundaries from docs/ARCHITECTURE.md (Frontend › Rules):
//   app/      imports features/*/index, ui/ and lib/
//   features/ imports ui/, lib/ and other features' index only
//   ui/       imports nothing from features/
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

export default tseslint.config(
  { ignores: [".next/**", "node_modules/**", "next-env.d.ts"] },
  {
    files: ["**/*.{ts,tsx,mts,mjs}"],
    extends: [tseslint.configs.base],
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
);
