import { Suspense } from "react";
import Explorer from "@/components/explorer";
export default function Page() {
  return (
    <Suspense
      fallback={
        <main>
          <p role="status">Opening the explorer…</p>
        </main>
      }
    >
      <Explorer />
    </Suspense>
  );
}
