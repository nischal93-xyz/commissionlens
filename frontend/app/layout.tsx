import type { Metadata } from "next";
import "./globals.css";
import "@xyflow/react/style.css";

export const metadata: Metadata = {
  title: "CommissionLens",
  description: "Simulated Modbus TCP commissioning validator (synthetic data only)",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
