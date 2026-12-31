import { Workspace } from "@/components/workspace";
import "./globals.css";
import "./workspace.css";
import "./tools.css";

export const metadata = {
  title: "SyntaxAI",
  description: "Plan Instagram campaigns, prepare graphics and reels, and review posts and replies in SyntaxAI.",
  authors: [{ name: "Daksh Arora" }],
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preload" href="/fonts/nunito-latin-wght-normal.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
      </head>
      <body>
        <Workspace>{children}</Workspace>
      </body>
    </html>
  );
}
