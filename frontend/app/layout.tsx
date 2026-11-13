import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "NIDS · Data explorer",
  description: "Explore people and households across four NIDS waves.",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
