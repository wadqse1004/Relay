import { lazy } from "react";

export const ApprovalInboxPage = lazy(
  () => import("../pages/ApprovalInboxPage")
);
export const ChatPage = lazy(() => import("../pages/ChatPage"));
export const ComingSoonPage = lazy(() => import("../pages/ComingSoonPage"));
export const DashboardPage = lazy(() => import("../pages/DashboardPage"));
export const IssuesPage = lazy(() => import("../pages/IssuesPage"));
export const LeavePage = lazy(() => import("../pages/LeavePage"));
export const LoginPage = lazy(() => import("../pages/LoginPage"));
export const UsersPage = lazy(() => import("../pages/UsersPage"));
