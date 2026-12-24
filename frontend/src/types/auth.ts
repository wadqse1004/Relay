export type AuthUser = {
  id: number;
  employee_no: string;
  name: string;
  email: string;
  department_id: number | null;
  department_name: string | null;
  roles: string[];
};

export type LoginRequest = {
  email: string;
  password: string;
};

export type LoginResponse = {
  access_token: string;
  token_type: string;
};
