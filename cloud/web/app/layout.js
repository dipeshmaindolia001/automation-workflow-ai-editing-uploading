import "./globals.css";

export const metadata = {
  title: "Mentskool Cloud Video Studio",
  description: "Automated 9:16 YouTube Shorts & Instagram Reels Control Panel",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
