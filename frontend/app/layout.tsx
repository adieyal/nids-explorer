import type { Metadata } from "next";
import { Suspense } from "react";
import { Shell } from "@/features/shell";
import "@/styles/tokens.css";
import "./globals.css";
export const metadata: Metadata = {
  title: "NIDS · Data explorer",
  description: "Explore people and households across four NIDS waves.",
};
// Views read the URL on the client. Rendering on demand keeps the first paint
// showing the shell, as the old catch-all route did, instead of a prerendered
// Suspense fallback.
export const dynamic = "force-dynamic";
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <Suspense
          fallback={
            <main>
              <p role="status">Opening the explorer…</p>
            </main>
          }
        >
          <Shell>{children}</Shell>
        </Suspense>
      </body>
    </html>
  );
}
