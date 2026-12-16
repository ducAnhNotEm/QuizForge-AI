"use client";

import React, { useState } from "react";
import {
  Activity,
  BarChart3,
  BookOpen,
  CheckCircle2,
  FolderPlus,
  GraduationCap,
  Menu,
  MessageCircle,
  Sparkles,
  Target,
  WifiOff,
  X,
} from "lucide-react";
import type { Course, HealthData } from "@/lib/types";

export type AppTab = "workspace" | "exam" | "results" | "assistant";

interface AppShellProps {
  activeTab: AppTab;
  onSelectTab: (tab: AppTab) => void;
  courses: Course[];
  selectedCourseId: string | null;
  onSelectCourse: (courseId: string) => void;
  onOpenCreateCourse: () => void;
  health: HealthData | null;
  healthError: string | null;
  questionCount: number;
  children: React.ReactNode;
}

const NAV_ITEMS: Array<{
  id: AppTab;
  label: string;
  hint: string;
  icon: React.ReactNode;
}> = [
  {
    id: "workspace",
    label: "Không gian học",
    hint: "Tài liệu & tạo đề",
    icon: <GraduationCap className="h-[18px] w-[18px]" />,
  },
  {
    id: "exam",
    label: "Bài kiểm tra",
    hint: "Làm đề dễ → khó",
    icon: <Target className="h-[18px] w-[18px]" />,
  },
  {
    id: "results",
    label: "Kết quả học tập",
    hint: "Mức nhận thức",
    icon: <BarChart3 className="h-[18px] w-[18px]" />,
  },
  {
    id: "assistant",
    label: "Trợ lý học tập",
    hint: "Hỏi đáp từ tài liệu",
    icon: <MessageCircle className="h-[18px] w-[18px]" />,
  },
];

export function AppShell({
  activeTab,
  onSelectTab,
  courses,
  selectedCourseId,
  onSelectCourse,
  onOpenCreateCourse,
  health,
  healthError,
  questionCount,
  children,
}: AppShellProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const selectedCourse = courses.find((course) => course.id === selectedCourseId) || null;

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-surface-container-lowest">
      <div className="flex flex-col">
        <div className="flex h-16 items-center justify-between border-b border-outline-variant/25 px-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-primary to-primary-container text-on-primary shadow-sm">
              <Sparkles className="h-5 w-5" />
            </div>
            <div className="flex flex-col leading-tight">
              <span className="font-headline text-[17px] font-bold tracking-tight text-primary">
                QuizForge
              </span>
              <span className="text-[11px] font-medium text-on-surface-variant">
                Cognitive Studio
              </span>
            </div>
          </div>
          <span className="rounded-full bg-primary-fixed px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-on-primary-fixed">
            MVP
          </span>
        </div>

        <div className="mx-3 mt-4 rounded-xl bg-surface-container-low p-3">
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-outline">
              Học phần
            </span>
            <button
              type="button"
              onClick={onOpenCreateCourse}
              className="inline-flex cursor-pointer items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-primary transition-colors hover:bg-primary-fixed/70"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              <span>Tạo mới</span>
            </button>
          </div>
          {courses.length === 0 ? (
            <button
              type="button"
              onClick={onOpenCreateCourse}
              className="w-full cursor-pointer rounded-lg border border-dashed border-primary/40 bg-surface-container-lowest px-2.5 py-2 text-left text-xs font-medium text-primary transition-colors hover:bg-primary-fixed/30"
            >
              + Tạo học phần đầu tiên để bắt đầu
            </button>
          ) : (
            <select
              aria-label="Chọn học phần"
              value={selectedCourseId || ""}
              onChange={(event) => onSelectCourse(event.target.value)}
              className="w-full rounded-lg border border-outline-variant/40 bg-surface-container-lowest px-2.5 py-2 text-xs font-semibold text-on-surface outline-none focus:ring-2 focus:ring-primary"
            >
              {courses.map((course) => (
                <option key={course.id} value={course.id}>
                  {course.name}
                </option>
              ))}
            </select>
          )}
        </div>

        <nav className="mt-4 flex flex-col gap-1 px-3">
          {NAV_ITEMS.map((item) => {
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onSelectTab(item.id);
                  setMobileMenuOpen(false);
                }}
                className={`flex cursor-pointer items-center justify-between rounded-xl px-3 py-2.5 text-left text-sm font-semibold transition-all ${
                  isActive
                    ? "bg-primary-fixed text-primary shadow-xs"
                    : "text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  <span className="flex flex-col">
                    <span>{item.label}</span>
                    <span className="text-[10px] font-medium text-outline">
                      {item.hint}
                    </span>
                  </span>
                </span>
                {item.id === "results" && questionCount > 0 ? (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                      isActive
                        ? "bg-primary text-on-primary"
                        : "bg-surface-container-high text-on-surface-variant"
                    }`}
                  >
                    {questionCount}
                  </span>
                ) : null}
              </button>
            );
          })}
        </nav>

        <div className="mx-3 mt-5 rounded-xl border border-outline-variant/30 bg-surface-container-lowest p-3">
          <p className="text-[11px] font-bold uppercase tracking-wider text-outline">
            3 bước để học
          </p>
          <ol className="mt-2 space-y-2 text-[11px] leading-snug text-on-surface-variant">
            <li className="flex gap-2">
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-primary-fixed text-[10px] font-bold text-primary">
                1
              </span>
              Tải tài liệu PDF, DOCX hoặc TXT.
            </li>
            <li className="flex gap-2">
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-primary-fixed text-[10px] font-bold text-primary">
                2
              </span>
              Tạo một đề trải đều trên tài liệu.
            </li>
            <li className="flex gap-2">
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-primary-fixed text-[10px] font-bold text-primary">
                3
              </span>
              Làm đề và xem mức nhận thức.
            </li>
          </ol>
        </div>
      </div>

      <div className="m-3 rounded-xl bg-surface-container-low p-3">
        {health ? (
          <div className="flex items-start gap-2.5">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-secondary" />
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-bold text-on-surface">
                FastAPI Online
              </p>
              <p className="truncate text-[11px] text-on-surface-variant">
                Prompt {health.prompt_version} · {health.question_count} câu
              </p>
            </div>
          </div>
        ) : (
          <div className="flex items-start gap-2.5">
            <WifiOff className="mt-0.5 h-4 w-4 shrink-0 text-error" />
            <div className="min-w-0 flex-1">
              <p className="text-xs font-bold text-error">Backend Offline</p>
              <p className="mt-0.5 text-[11px] leading-snug text-on-surface-variant">
                {healthError || "Chạy uvicorn backend.app:app --port 8000"}
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-surface text-on-surface">
      <aside className="fixed left-0 top-0 z-40 hidden h-full w-[248px] shadow-[0_1px_8px_rgba(0,0,0,0.04)] lg:block">
        {sidebarContent}
      </aside>

      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-on-surface/40 backdrop-blur-xs"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div className="relative z-10 h-full w-[264px] shadow-xl">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(false)}
              className="absolute right-2 top-3 cursor-pointer rounded-lg p-1.5 text-on-surface-variant hover:bg-surface-container"
              aria-label="Đóng menu"
            >
              <X className="h-5 w-5" />
            </button>
            {sidebarContent}
          </div>
        </div>
      )}

      <div className="lg:pl-[248px]">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-outline-variant/25 bg-surface/85 px-4 backdrop-blur-xl lg:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="cursor-pointer rounded-lg p-2 text-on-surface-variant hover:bg-surface-container lg:hidden"
              aria-label="Mở menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex min-w-0 items-center gap-2">
              <BookOpen className="hidden h-5 w-5 shrink-0 text-primary sm:block" />
              <span className="truncate font-headline text-base font-semibold text-on-surface">
                {selectedCourse ? selectedCourse.name : "QuizForge-AI"}
              </span>
            </div>
          </div>

          <div
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
              health
                ? "bg-secondary-container text-on-secondary-container"
                : "bg-error-container text-on-error-container"
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            <span>{health ? "API Sẵn sàng" : "Mất kết nối"}</span>
          </div>
        </header>

        <main className="mx-auto max-w-[1200px] px-4 py-6 lg:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}
