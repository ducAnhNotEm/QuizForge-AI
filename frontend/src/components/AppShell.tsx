"use client";

import React, { useState } from "react";
import {
  Activity,
  BookOpen,
  CheckCircle2,
  FolderPlus,
  GitBranch,
  GraduationCap,
  History,
  Layers,
  Menu,
  Play,
  Search,
  Sparkles,
  Target,
  WifiOff,
  X,
} from "lucide-react";
import type { Course, HealthData } from "@/lib/types";

export type AppTab =
  | "workspace"
  | "diagnostic"
  | "bank"
  | "mastery"
  | "history";

interface AppShellProps {
  activeTab: AppTab;
  onSelectTab: (tab: AppTab) => void;
  courses: Course[];
  selectedCourseId: string | null;
  onSelectCourse: (courseId: string) => void;
  onOpenCreateCourse: () => void;
  health: HealthData | null;
  healthError: string | null;
  draftCount: number;
  acceptedCount: number;
  totalQuestions: number;
  searchQuery: string;
  onSearchQueryChange: (q: string) => void;
  onRunGlobalSearch: () => void;
  onStartQuickPractice: () => void;
  children: React.ReactNode;
}

export function AppShell({
  activeTab,
  onSelectTab,
  courses,
  selectedCourseId,
  onSelectCourse,
  onOpenCreateCourse,
  health,
  healthError,
  draftCount,
  acceptedCount,
  totalQuestions,
  searchQuery,
  onSearchQueryChange,
  onRunGlobalSearch,
  onStartQuickPractice,
  children,
}: AppShellProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const navItems: Array<{
    id: AppTab;
    label: string;
    icon: React.ReactNode;
    badge?: string;
    preserveTag?: boolean;
  }> = [
    {
      id: "workspace",
      label: "Không gian học",
      icon: <GraduationCap className="h-[18px] w-[18px]" />,
    },
    {
      id: "diagnostic",
      label: "Kiểm tra đầu vào",
      icon: <Target className="h-[18px] w-[18px]" />,
    },
    {
      id: "bank",
      label: "Kho câu hỏi",
      icon: <Layers className="h-[18px] w-[18px]" />,
      badge: totalQuestions > 0 ? String(totalQuestions) : undefined,
    },
    {
      id: "mastery",
      label: "Bản đồ năng lực",
      icon: <GitBranch className="h-[18px] w-[18px]" />,
      preserveTag: true,
    },
    {
      id: "history",
      label: "Lịch sử luyện tập",
      icon: <History className="h-[18px] w-[18px]" />,
      preserveTag: true,
    },
  ];

  const selectedCourse = courses.find((c) => c.id === selectedCourseId) || null;

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-surface-container-lowest">
      <div className="flex flex-col">
        {/* Brand */}
        <div className="flex h-16 items-center justify-between px-4 border-b border-outline-variant/25">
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

        {/* Course Selector */}
        <div className="mx-3 mt-4 rounded-xl bg-surface-container-low p-3">
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-outline">
              Học phần (Course)
            </span>
            <button
              type="button"
              onClick={onOpenCreateCourse}
              className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-primary hover:bg-primary-fixed/70 transition-colors cursor-pointer"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              <span>Tạo mới</span>
            </button>
          </div>
          {courses.length === 0 ? (
            <button
              type="button"
              onClick={onOpenCreateCourse}
              className="w-full rounded-lg border border-dashed border-primary/40 bg-surface-container-lowest px-2.5 py-2 text-left text-xs font-medium text-primary hover:bg-primary-fixed/30 transition-colors cursor-pointer"
            >
              + Tạo học phần đầu tiên để bắt đầu
            </button>
          ) : (
            <select
              aria-label="Chọn học phần"
              value={selectedCourseId || ""}
              onChange={(e) => onSelectCourse(e.target.value)}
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

        {/* Navigation */}
        <nav className="mt-4 flex flex-col gap-1 px-3">
          {navItems.map((item) => {
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onSelectTab(item.id);
                  setMobileMenuOpen(false);
                }}
                className={`flex items-center justify-between rounded-xl px-3 py-2.5 text-left text-sm font-semibold transition-all cursor-pointer ${
                  isActive
                    ? "bg-primary-fixed text-primary shadow-xs"
                    : "text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  <span>{item.label}</span>
                </span>
                {item.badge ? (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                      isActive
                        ? "bg-primary text-on-primary"
                        : "bg-surface-container-high text-on-surface-variant"
                    }`}
                  >
                    {item.badge}
                  </span>
                ) : item.preserveTag ? (
                  <span className="rounded-full bg-surface-container px-1.5 py-0.5 text-[10px] font-medium text-outline">
                    Local
                  </span>
                ) : null}
              </button>
            );
          })}
        </nav>

        {/* Review Queue Quick Summary */}
        {selectedCourse && totalQuestions > 0 && (
          <div className="mx-3 mt-5 rounded-xl border border-outline-variant/30 bg-surface-container-lowest p-3 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-on-surface-variant">
                Trạng thái ngân hàng
              </span>
              <span className="font-bold text-primary">{totalQuestions} câu</span>
            </div>
            <div className="grid grid-cols-2 gap-1.5 text-[11px]">
              <div className="rounded-lg bg-tertiary-fixed/50 px-2 py-1 text-on-tertiary-fixed font-semibold">
                Chờ duyệt: {draftCount}
              </div>
              <div className="rounded-lg bg-secondary-container/50 px-2 py-1 text-on-secondary-container font-semibold">
                Đã duyệt: {acceptedCount}
              </div>
            </div>
            <button
              type="button"
              onClick={onStartQuickPractice}
              className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-primary px-3 py-2 text-xs font-semibold text-on-primary hover:bg-primary-container transition-colors cursor-pointer"
            >
              <Play className="h-3.5 w-3.5" />
              <span>Luyện tập ngay</span>
            </button>
          </div>
        )}
      </div>

      {/* Footer Backend Connection Card */}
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
      {/* Desktop Sidebar */}
      <aside className="fixed left-0 top-0 z-40 hidden h-full w-[248px] shadow-[0_1px_8px_rgba(0,0,0,0.04)] lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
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
              className="absolute right-2 top-3 rounded-lg p-1.5 text-on-surface-variant hover:bg-surface-container"
              aria-label="Đóng menu"
            >
              <X className="h-5 w-5" />
            </button>
            {sidebarContent}
          </div>
        </div>
      )}

      {/* Main Column */}
      <div className="lg:pl-[248px]">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-outline-variant/25 bg-surface/85 px-4 backdrop-blur-xl lg:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="rounded-lg p-2 text-on-surface-variant hover:bg-surface-container lg:hidden"
              aria-label="Mở menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 min-w-0">
              <BookOpen className="hidden h-5 w-5 shrink-0 text-primary sm:block" />
              <span className="truncate font-headline text-base font-semibold text-on-surface">
                {selectedCourse
                  ? selectedCourse.name
                  : "QuizForge-AI Copilot"}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {/* Search bar wired to RAG search */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                onRunGlobalSearch();
              }}
              className="relative hidden md:flex items-center w-64 xl:w-80"
            >
              <Search className="pointer-events-none absolute left-3 h-4 w-4 text-outline" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => onSearchQueryChange(e.target.value)}
                placeholder="Tìm đoạn trích RAG trong môn..."
                className="h-9 w-full rounded-xl bg-surface-container-low pl-9 pr-14 text-xs text-on-surface placeholder:text-outline outline-none focus:bg-surface-container-lowest focus:ring-2 focus:ring-primary transition-all"
              />
              <button
                type="submit"
                className="absolute right-1.5 rounded-lg bg-surface-container-high px-2 py-1 text-[10px] font-semibold text-on-surface-variant hover:bg-primary hover:text-on-primary transition-colors cursor-pointer"
              >
                Tìm
              </button>
            </form>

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
          </div>
        </header>

        <main className="mx-auto max-w-[1320px] px-4 py-6 lg:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}
