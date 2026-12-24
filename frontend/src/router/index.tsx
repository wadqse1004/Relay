import { createBrowserRouter } from "react-router-dom";

import ProtectedRoute from "../components/ProtectedRoute";
import MainLayout from "../layouts/MainLayout";
import ApprovalInboxPage from "../pages/ApprovalInboxPage";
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
    ],
  },
]);
