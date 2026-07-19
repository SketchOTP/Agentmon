import ThemeToggle from "@/components/ThemeToggle";
import DashboardNav from "@/components/DashboardNav";

import "@/components/pixel/pixel.css";

import "./globals.css";

export const metadata = {
  title: "AgentMon",
  description: "Local-first artificial creature-mind dashboard",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" data-theme="pixel" suppressHydrationWarning>
      <body>
        <div className="app-shell">
          <header className="app-header">
            <div className="brand">
              <span className="brand-mark" aria-hidden="true" />
              <div>
                <p className="brand-eyebrow">AgentMon</p>
                <h1 className="brand-title">World Map</h1>
              </div>
            </div>
            <ThemeToggle />
          </header>
          <div className="app-body">
            <aside className="app-sidebar">
              <DashboardNav />
            </aside>
            <main className="app-main">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
