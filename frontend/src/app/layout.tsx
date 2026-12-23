import "./globals.css";
import "./workspace.css";

export const metadata = {
  title: "Twiggy Genie — AI Food Discovery & Ordering",
  description:
    "Conversational Indian food discovery, personalized meal recommendations, group ordering, and live simulated tracking.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-background text-foreground antialiased selection:bg-[#f7d8c8] selection:text-[#6e2107]">
        {children}
      </body>
    </html>
  );
}
