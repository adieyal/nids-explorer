import type { Metadata } from "next";
import localFont from "next/font/local";
import { headers } from "next/headers";
import { Shell } from "@/features/shell";
import { loadSession } from "@/lib/page";
import "@/styles/tokens.css";
import "./globals.css";
// Self-hosted so builds stay offline. tokens.css reads these variables in
// --font-body and --font-mono. Licence: app/fonts/OFL.txt.
const sans = localFont({
  src: "./fonts/SourceSans3VF-Upright.woff2",
  weight: "200 900",
  style: "normal",
  display: "swap",
  variable: "--font-source-sans",
});
const mono = localFont({
  src: "./fonts/SourceCodePro-Regular.woff2",
  weight: "400",
  style: "normal",
  display: "swap",
  variable: "--font-source-code",
});
export const metadata: Metadata = {
  title: "NIDS · Data explorer",
  description: "Explore people and households across four NIDS waves.",
};
// Every route renders on demand, so the shell's useSearchParams needs no
// Suspense boundary. There deliberately is none around the page: streaming
// would start before a page can call notFound(), and unknown pages such as
// /concepts/<missing key> would answer 200 instead of 404.
export const dynamic = "force-dynamic";
export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  // The shell's saved cohorts come from the same per-request session fetch
  // as the page's view.
  const session = await loadSession((await headers()).get("cookie") ?? "");
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>
        <Shell session={session}>{children}</Shell>
      </body>
    </html>
  );
}
