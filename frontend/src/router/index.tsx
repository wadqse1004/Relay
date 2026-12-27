import { Suspense, type ReactNode } from "react";
import { createBrowserRouter } from "react-router-dom";

import ProtectedRoute from "../components/ProtectedRoute";
import MainLayout from "../layouts/MainLayout";
import {
  ApprovalInboxPage,
  ChatPage,
  ComingSoonPage,
  DashboardPage,
  IssuesPage,
  LeavePage,
  LoginPage,
} from "./lazyPages";

function withRouteSuspense(element: ReactNode) {
  return (
    <Suspense
      fallback={
        <div className="auth-loading-screen" role="status" aria-live="polite">
          화면을 불러오는 중입니다...
        </div>
      }
    >
      {element}
    </Suspense>
  );
}

export const router = createBrowserRouter([
  {
    path: "/login",
    element: withRouteSuspense(<LoginPage />),
  },
  {
    path: "/",
    element: (
      <ProtectedRoute>
        <MainLayout />
      </ProtectedRoute>
    ),
    children: [
      {
        index: true,
        element: withRouteSuspense(<DashboardPage />),
      },
      {
        path: "/leave",
        element: withRouteSuspense(<LeavePage />),
      },
      {
        path: "/approvals",
        element: withRouteSuspense(<ApprovalInboxPage />),
      },
      {
        path: "/issues",
        element: withRouteSuspense(<IssuesPage />),
      },
      {
        path: "/chat",
        element: withRouteSuspense(<ChatPage />),
      },
      {
        path: "/users",
        element: withRouteSuspense(
          <ComingSoonPage
            title="임직원 관리 (준비 중)"
            description="임직원 관리 기능은 MVP 이후 단계(Backlog)에서 제공될 예정입니다."
          />
        ),
      },
      {
        path: "/departments",
        element: withRouteSuspense(
          <ComingSoonPage
            title="부서 관리 (준비 중)"
            description="부서 관리 기능은 MVP 이후 단계(Backlog)에서 제공될 예정입니다."
          />
        ),
      },
    ],
  },
]);
