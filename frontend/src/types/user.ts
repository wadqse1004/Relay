export type UserDirectoryItem = {
  id: number;
  employee_no: string;
  name: string;
  department_id: number | null;
  department_name: string | null;
  roles: string[];
  is_active: boolean;
};
