import { createBrowserRouter } from "react-router-dom";

import ProtectedRoute from "../components/ProtectedRoute";
import MainLayout from "../layouts/MainLayout";
import ApprovalInboxPage from "../pages/ApprovalInboxPage";
import ChatPage from "../pages/ChatPage";
import ComingSoonPage from "../pages/ComingSoonPage";
import DashboardPage from "../pages/DashboardPage";
import IssuesPage from "../pages/IssuesPage";
import LeavePage from "../pages/LeavePage";
import LoginPage from "../pages/LoginPage";

export const router = createBrowserRouter([
  {
    path: "/login",
    element: <LoginPage />,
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
        element: <DashboardPage />,
      },
      {
        path: "/leave",
        element: <LeavePage />,
      },
      {
        path: "/approvals",
        element: <ApprovalInboxPage />,
      },
      {
        path: "/issues",
        element: <IssuesPage />,
      },
      {
        path: "/chat",
        element: <ChatPage />,
      },
      {
        path: "/users",
        element: (
          <ComingSoonPage
            title="임직원 관리 (준비 중)"
            description="임직원 관리 기능은 MVP 이후 단계(Backlog)에서 제공될 예정입니다."
          />
        ),
      },
      {
        path: "/departments",
        element: (
          <ComingSoonPage
            title="부서 관리 (준비 중)"
            description="부서 관리 기능은 MVP 이후 단계(Backlog)에서 제공될 예정입니다."
          />
        ),
      },
    ],
  },
]);
