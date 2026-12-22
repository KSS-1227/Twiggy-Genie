import "./globals.css";

export const metadata = {
  title: "Twiggy Genie",
  description: "Conversational food ordering, in development.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body className="bg-background text-foreground antialiased">{children}</body></html>;
}
import "./workspace.css";
