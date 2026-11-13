import Link from "next/link";
// Unknown paths used to reach the backend, which answered 404 with this message.
export default function NotFound() {
  return (
    <main id="main" tabIndex={-1} aria-busy={false}>
      <section className="page-error" role="alert">
        <h1>Could not open this view</h1>
        <p>
          The requested URL was not found on the server. If you entered the URL
          manually please check your spelling and try again.
        </p>
        <Link prefetch={false} href="/">
          Back to overview
        </Link>
      </section>
    </main>
  );
}
