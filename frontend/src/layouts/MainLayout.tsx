import { Outlet } from "react-router-dom";

import Header from "../components/Header";
import NotificationSettingsModal from "../components/NotificationSettingsModal";
import NotificationToastContainer from "../components/NotificationToastContainer";
import Sidebar from "../components/Sidebar";
import NotificationProvider from "../contexts/NotificationProvider";
import { useAuth } from "../hooks/useAuth";

export default function MainLayout() {
  const { user } = useAuth();

  return (
    <NotificationProvider key={user?.id ?? "guest"}>
      <div className="app-layout">
        <Sidebar />

        <div className="app-content">
          <Header />

          <main className="main-content">
            <Outlet />
          </main>
        </div>

        <NotificationToastContainer />
        <NotificationSettingsModal />
      </div>
    </NotificationProvider>
  );
}
