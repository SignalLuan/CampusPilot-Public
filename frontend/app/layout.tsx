import type { Metadata } from "next";
import {AccountProviders} from "@/components/account-providers";
import "./globals.css";
import "./desktop.css";
import "./updates.css";
import "./profile.css";
import "./direction-scoring.css";
import "./following.css";
import "./app-shell.css";
import "./assistant.css";
import "./actions.css";
import "./assistant-simple.css";
import "./actions-simple.css";
import "./chat-polish.css";
import "./experience-polish.css";
import "./typography.css";
import "./assistant-mobile.css";
import "./usability.css";
import "./clarity.css";
import "./import-compact.css";
import "./guide-video.css";

export const metadata: Metadata = {
  title: {default:"公开机会 · CampusPilot", template:"%s · CampusPilot"},
  description:"查阅公开校园机会样本，逐项核对申请条件、关键日期与原文依据。",
  robots:{index:false,follow:false},
};

export default function RootLayout({children}: Readonly<{children:React.ReactNode}>) {
  return <html lang="zh-CN"><body>
    <a className="skip-link" href="#main">跳至主要内容</a>
    <AccountProviders>{children}</AccountProviders>
  </body></html>;
}
