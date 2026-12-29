import Link from "next/link";
import "./globals.css";

export const metadata = { title: "AI Marketing Manager" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="border-b border-border bg-white">
          <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-5">
            <Link href="/" className="font-semibold tracking-tight">AI Marketing Manager</Link>
            <span className="text-sm text-primary">Applied AI Club</span>
          </div>
        </header>
        <main className="mx-auto max-w-5xl px-6 py-12">{children}</main>
      </body>
    </html>
  );
}
