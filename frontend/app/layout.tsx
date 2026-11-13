import type { Metadata } from "next";
import { Shell } from "@/features/shell";
import "@/styles/tokens.css";
import "./globals.css";
export const metadata: Metadata = {
  title: "NIDS · Data explorer",
  description: "Explore people and households across four NIDS waves.",
};
// Every route renders on demand, so the shell's useSearchParams needs no
// Suspense boundary. There deliberately is none around the page: streaming
// would start before a page can call notFound(), and unknown pages such as
// /concepts/<missing key> would answer 200 instead of 404.
export const dynamic = "force-dynamic";
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
