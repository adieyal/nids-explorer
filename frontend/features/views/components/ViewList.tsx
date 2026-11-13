"use client";
import Link from "next/link";
import { href } from "@/lib/api";
import { deleteView, updateView } from "../actions";
import { applyView, describeView, type SavedView } from "../api";
import { ViewNameField, ViewSheet } from "./ViewMenu";
import styles from "./Views.module.css";

// The saved views: each opens the overview with the view applied to `scope`
// (the URL's cohort scope), and can be renamed or deleted.
export function ViewList({ views, scope }: { views: SavedView[]; scope: URLSearchParams }) {
  return (
    <table className={styles.table}>
      <thead>
        <tr>
          <th scope="col">View</th>
          <th scope="col">Holds</th>
          <th scope="col">Updated</th>
          <th scope="col">
            <span className={styles.hidden}>Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {views.map((view) => (
          <tr key={view.id}>
            <th scope="row">
              <Link href={href("/", applyView(view, scope))}>{view.name}</Link>
              {view.issues.length ? (
                <ul className={styles.issues}>
                  {view.issues.map((issue, index) => (
                    <li key={index}>
                      {issue.concept ? <code>{issue.concept}</code> : null}
                      {issue.concept ? ": " : ""}
                      {issue.message}
                    </li>
                  ))}
                </ul>
              ) : null}
            </th>
            <td data-label="Holds">{describeView(view)}</td>
            <td data-label="Updated">{view.updated.slice(0, 10)}</td>
            <td>
              <div className={styles.actions}>
                <ViewSheet
                  label="Rename"
                  title={`Rename “${view.name}”`}
                  action={updateView}
                  hidden={{ id: view.id }}
                  submit="Rename"
                  variant="ghost"
                >
                  <ViewNameField defaultValue={view.name} />
                </ViewSheet>
                <ViewSheet
                  label="Delete"
                  title={`Delete “${view.name}”?`}
                  action={deleteView}
                  hidden={{ id: view.id }}
                  submit="Delete"
                  variant="danger"
                >
                  <p className={styles.note}>
                    Links naming this view keep their wave and charts; they no
                    longer show its name.
                  </p>
                </ViewSheet>
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
