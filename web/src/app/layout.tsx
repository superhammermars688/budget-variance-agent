import type { Metadata, Viewport } from "next";
import { IBM_Plex_Sans, IBM_Plex_Sans_Condensed } from "next/font/google";
import Link from "next/link";
import { Nav } from "@/components/Nav";
import { A, BASE, WRAP } from "@/components/ui";
import { NOTES, SITE } from "@/content";
import { DASHBOARDS } from "@/lib/dashboards";
import "./globals.css";

// The fonts are downloaded at build time and served with the page.
const plex = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-plex", display: "swap" });
const cond = IBM_Plex_Sans_Condensed({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-plex-cond", display: "swap" });

export const metadata: Metadata = {
  title: { default: `${SITE.name}: why is the result below budget?`, template: `%s · ${SITE.name}` },
  description: SITE.description,
  authors: [{ name: SITE.author }],
  icons: { icon: `${BASE}/favicon.svg` },
  openGraph: { title: SITE.name, description: SITE.description, type: "website", locale: "en_GB" },
};

export const viewport: Viewport = { themeColor: "#ffffff", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-GB" className={`${plex.variable} ${cond.variable}`}>
      <body>
        <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-3 focus:z-50 focus:bg-white focus:px-3 focus:py-2 focus:text-link">Skip to content</a>
        <header className="sticky top-0 z-40 border-b border-line bg-white">
          <div className={`${WRAP} flex flex-wrap items-center justify-between gap-x-8`}>
            <Link href="/" className="flex items-center gap-2.5 pt-3 font-semibold text-ink sm:py-3">
              <span aria-hidden className="block w-6"><span className="block h-2 w-6 border-[1.5px] border-ink" /><span className="mt-0.5 flex gap-px"><span className="h-2 w-4 bg-ink" /><span className="h-2 grow bg-bad" /></span></span>
              {SITE.name}
            </Link>
            <Nav dashboards={DASHBOARDS.length > 0} />
          </div>
        </header>
        <main id="main">{children}</main>
        <footer className="border-t border-line">
          <div className={`${WRAP} space-y-1 py-10 text-[0.95rem]`}>
            {NOTES.map((n) => <p key={n}>{n}</p>)}
            {SITE.repo && <p><A href={SITE.repo}>Code, data and all test results</A></p>}
          </div>
        </footer>
      </body>
    </html>
  );
}
