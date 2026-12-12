export const metadata = {
  title: "Bot Cognitivo",
  description: "Agente autónomo local sobre Ollama — 10 subagentes, sin API keys",
};

import "./globals.css";
import { ThemeProvider } from "next-themes";
import Chat from "@/components/Chat";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es" suppressHydrationWarning>
      <body className="antialiased">
        <ThemeProvider attribute="class" defaultTheme="dark" enableSystem={false}>
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}
