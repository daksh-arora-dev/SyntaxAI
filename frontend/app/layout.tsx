import { Workspace } from "@/components/workspace";
import "./globals.css";

export const metadata = { title: "AI Marketing Manager" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Workspace>{children}</Workspace>
      </body>
    </html>
  );
}
