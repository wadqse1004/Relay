export type MentionTargetType = "USER" | "DEPARTMENT" | "ALL";

export type MentionTargetItem = {
  target_type: MentionTargetType;
  target_id: number | null;
  label: string;
  department_name: string | null;
};

export type MentionInput = {
  target_type: MentionTargetType;
  target_id: number | null;
};
