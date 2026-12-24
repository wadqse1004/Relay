import { useAuth } from "../hooks/useAuth";

export default function DashboardPage() {
  const { user } = useAuth();

  return (
    <div>
      <h1>Relay Dashboard</h1>
      {user ? (
        <p>
          {user.name} ({user.employee_no})
          {user.department_name ? ` · ${user.department_name}` : ""}님,
          환영합니다.
        </p>
      ) : (
        <p>로그인 성공</p>
      )}
    </div>
  );
}
