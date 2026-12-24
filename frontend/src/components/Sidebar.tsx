import { Link, NavLink } from "react-router-dom";

export default function Sidebar() {
  const logoSrc = "/branding/relay-logo-light.png";

  return (
    <aside className="sidebar">
      <img
        src={logoSrc}
        alt="Relay"
        style={{
          width: "135px",
          height: "auto",
          objectFit: "contain",
        }}
      />

      <nav>
        <ul>
          <li>
            <Link to="/">Dashboard</Link>
          </li>

          <li>
            <NavLink to="/leave">전자결재 · 연차</NavLink>
          </li>

          <li>
            <NavLink to="/approvals">결재함</NavLink>
          </li>

          <li>
            <NavLink to="/issues">이슈 관리</NavLink>
          </li>

          <li>
            <NavLink to="/chat">채팅</NavLink>
          </li>

          <li className="sidebar-menu-disabled" aria-disabled="true">
            <span>Users</span>
            <small className="sidebar-soon-badge">준비 중</small>
          </li>

          <li className="sidebar-menu-disabled" aria-disabled="true">
            <span>Departments</span>
            <small className="sidebar-soon-badge">준비 중</small>
          </li>
        </ul>
      </nav>
    </aside>
  );
}
