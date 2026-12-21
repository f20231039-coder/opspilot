import type { Metadata } from "next";
import { Red_Hat_Display, Red_Hat_Text, Spline_Sans_Mono } from "next/font/google";
import "./globals.css";

// Self-hosted by next/font at build time: visitors' browsers never contact Google.
const display = Red_Hat_Display({ subsets: ["latin"], variable: "--font-display", display: "swap" });
const text = Red_Hat_Text({ subsets: ["latin"], variable: "--font-text", display: "swap" });
const code = Spline_Sans_Mono({ subsets: ["latin"], variable: "--font-code", display: "swap" });

export const metadata: Metadata = {
  title: "OpsPilot: AI agents that wait for your OK",
  description: "A multi-agent ops assistant that reads the right version of the docs, checks company data, and asks before it acts.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${display.variable} ${text.variable} ${code.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col bg-page text-ink font-sans">{children}</body>
    </html>
  );
}
