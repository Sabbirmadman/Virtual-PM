import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Virtual PM",
  description: "AI Requirements Manager — review queue & project dashboard",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>
        <div className="min-h-screen">
          <header className="border-b border-border">
            <nav className="mx-auto flex max-w-5xl items-center gap-6 px-6 py-4">
              <Link href="/" className="font-semibold">
                Virtual&nbsp;PM
              </Link>
              <Link href="/" className="text-sm opacity-70 hover:opacity-100">
                Projects
              </Link>
            </nav>
          </header>
          <main className="mx-auto max-w-5xl px-6 py-8">{children}</main>
        </div>
      </body>
    </html>
  );
}
