import { useEffect, useMemo, useState } from "react";
import {
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  X,
} from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { SwipeableBottomSheet } from "@/components/common/SwipeableBottomSheet";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import {
  formatPartsToDisplayDob,
  getMaxSelectableDobParts,
  isAtLeastAge,
  MIN_DOB_AGE_YEARS,
  MIN_DOB_YEAR,
  parseDisplayDob,
} from "@/utils/dob";
import { hapticLight, hapticSelection } from "@/utils/haptics";

interface DatePickerSheetProps {
  visible: boolean;
  value: string;
  onSelect: (formattedDob: string) => void;
  onClear?: () => void;
  onClose: () => void;
}

type PickerMode = "days" | "months" | "years";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;

const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
] as const;

const MONTH_SHORT_NAMES = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

interface SelectedDate {
  year: number;
  monthIndex: number; // 0-11
  day: number;
}

export function DatePickerSheet({
  visible,
  value,
  onSelect,
  onClear,
  onClose,
}: DatePickerSheetProps) {
  const maxParts = useMemo(() => getMaxSelectableDobParts(), []);
  const maxMonthIndex = maxParts.monthOneBased - 1;
  const defaultYear = Math.min(maxParts.year, new Date().getFullYear() - 18);

  const [mode, setMode] = useState<PickerMode>("days");
  const [viewYear, setViewYear] = useState(defaultYear);
  const [viewMonthIndex, setViewMonthIndex] = useState(0);
  const [selected, setSelected] = useState<SelectedDate | null>(null);

  useEffect(() => {
    if (!visible) return;
    setMode("days");

    const parsed = parseDisplayDob(value);
    if (
      parsed &&
      parsed.year <= maxParts.year &&
      isAtLeastAge(parsed.year, parsed.month, parsed.day, MIN_DOB_AGE_YEARS)
    ) {
      setSelected({
        year: parsed.year,
        monthIndex: parsed.month - 1,
        day: parsed.day,
      });
      setViewYear(parsed.year);
      setViewMonthIndex(parsed.month - 1);
      return;
    }

    setSelected(null);
    setViewYear(defaultYear);
    setViewMonthIndex(0);
  }, [visible, value, maxParts.year, defaultYear]);

  const yearsDesc = useMemo(() => {
    const list: number[] = [];
    for (let y = maxParts.year; y >= MIN_DOB_YEAR; y -= 1) {
      list.push(y);
    }
    return list;
  }, [maxParts.year]);

  const calendarCells = useMemo(() => {
    const firstWeekday = new Date(viewYear, viewMonthIndex, 1).getDay();
    const daysInMonth = new Date(viewYear, viewMonthIndex + 1, 0).getDate();
    const cells: Array<number | null> = [];

    for (let i = 0; i < firstWeekday; i += 1) {
      cells.push(null);
    }
    for (let d = 1; d <= daysInMonth; d += 1) {
      cells.push(d);
    }
    while (cells.length < 42) {
      cells.push(null);
    }
    return cells;
  }, [viewYear, viewMonthIndex]);

  const canGoPrevMonth =
    viewYear > MIN_DOB_YEAR || (viewYear === MIN_DOB_YEAR && viewMonthIndex > 0);

  const canGoNextMonth =
    viewYear < maxParts.year ||
    (viewYear === maxParts.year && viewMonthIndex < maxMonthIndex);

  const stepMonth = (delta: -1 | 1) => {
    if (delta === -1 && !canGoPrevMonth) return;
    if (delta === 1 && !canGoNextMonth) return;
    hapticSelection();

    let nextMonth = viewMonthIndex + delta;
    let nextYear = viewYear;
    if (nextMonth < 0) {
      nextMonth = 11;
      nextYear -= 1;
    } else if (nextMonth > 11) {
      nextMonth = 0;
      nextYear += 1;
    }
    setViewYear(nextYear);
    setViewMonthIndex(nextMonth);
  };

  const handleSelectYear = (year: number) => {
    hapticSelection();
    setViewYear(year);
    if (year === maxParts.year && viewMonthIndex > maxMonthIndex) {
      setViewMonthIndex(maxMonthIndex);
    }
    setMode("days");
  };

  const handleSelectMonth = (monthIndex: number) => {
    if (viewYear === maxParts.year && monthIndex > maxMonthIndex) return;
    hapticSelection();
    setViewMonthIndex(monthIndex);
    setMode("days");
  };

  const handleDayPress = (day: number) => {
    if (!isAtLeastAge(viewYear, viewMonthIndex + 1, day, MIN_DOB_AGE_YEARS)) {
      return;
    }
    hapticSelection();
    setSelected({ year: viewYear, monthIndex: viewMonthIndex, day });
  };

  const selectedPreview = selected
    ? formatPartsToDisplayDob(
        selected.year,
        selected.monthIndex + 1,
        selected.day
      )
    : null;

  const header = (
    <View style={styles.header}>
      <View style={styles.headerTextWrap}>
        <Text style={styles.title}>Select Date of Birth</Text>
        <Text style={styles.subtitle}>
          {selectedPreview
            ? `Selected: ${selectedPreview}`
            : `Format: DD/MM/YYYY (Must be ${MIN_DOB_AGE_YEARS}+ years old)`}
        </Text>
      </View>
      <TouchableOpacity
        onPress={() => {
          hapticLight();
          onClose();
        }}
        hitSlop={10}
        style={styles.closeBtn}
        accessibilityLabel="Close calendar"
      >
        <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
      </TouchableOpacity>
    </View>
  );

  return (
    <SwipeableBottomSheet
      visible={visible}
      onClose={onClose}
      header={header}
      heightRatio={0.78}
    >
      <View style={styles.body}>
        {/* Month / Year Navigation Bar */}
        <View style={styles.navBar}>
          <TouchableOpacity
            onPress={() => stepMonth(-1)}
            disabled={mode !== "days" || !canGoPrevMonth}
            hitSlop={8}
            style={[
              styles.navArrowBtn,
              (mode !== "days" || !canGoPrevMonth) && styles.navArrowDisabled,
            ]}
            accessibilityLabel="Previous month"
          >
            <ChevronLeft size={18} color={COLORS.textPrimary} strokeWidth={2} />
          </TouchableOpacity>

          <View style={styles.selectorPills}>
            <TouchableOpacity
              activeOpacity={0.8}
              onPress={() => {
                hapticSelection();
                setMode((prev) => (prev === "months" ? "days" : "months"));
              }}
              style={[
                styles.selectorPill,
                mode === "months" && styles.selectorPillActive,
              ]}
            >
              <Text
                style={[
                  styles.selectorPillText,
                  mode === "months" && styles.selectorPillTextActive,
                ]}
              >
                {MONTH_NAMES[viewMonthIndex]}
              </Text>
              <ChevronDown
                size={14}
                color={
                  mode === "months" ? COLORS.brandPrimary : COLORS.textSecondary
                }
                strokeWidth={2}
              />
            </TouchableOpacity>

            <TouchableOpacity
              activeOpacity={0.8}
              onPress={() => {
                hapticSelection();
                setMode((prev) => (prev === "years" ? "days" : "years"));
              }}
              style={[
                styles.selectorPill,
                mode === "years" && styles.selectorPillActive,
              ]}
            >
              <Text
                style={[
                  styles.selectorPillText,
                  mode === "years" && styles.selectorPillTextActive,
                ]}
              >
                {viewYear}
              </Text>
              <ChevronDown
                size={14}
                color={
                  mode === "years" ? COLORS.brandPrimary : COLORS.textSecondary
                }
                strokeWidth={2}
              />
            </TouchableOpacity>
          </View>

          <TouchableOpacity
            onPress={() => stepMonth(1)}
            disabled={mode !== "days" || !canGoNextMonth}
            hitSlop={8}
            style={[
              styles.navArrowBtn,
              (mode !== "days" || !canGoNextMonth) && styles.navArrowDisabled,
            ]}
            accessibilityLabel="Next month"
          >
            <ChevronRight size={18} color={COLORS.textPrimary} strokeWidth={2} />
          </TouchableOpacity>
        </View>

        {/* Calendar Content */}
        {mode === "days" ? (
          <View style={styles.calendarBox}>
            <View style={styles.weekdayRow}>
              {WEEKDAYS.map((day) => (
                <View key={day} style={styles.weekdayCell}>
                  <Text style={styles.weekdayText}>{day}</Text>
                </View>
              ))}
            </View>

            <View style={styles.daysGrid}>
              {calendarCells.map((day, idx) => {
                if (day === null) {
                  return <View key={`empty-${idx}`} style={styles.dayCell} />;
                }

                const selectable = isAtLeastAge(
                  viewYear,
                  viewMonthIndex + 1,
                  day,
                  MIN_DOB_AGE_YEARS
                );
                const isSelected =
                  selected?.year === viewYear &&
                  selected?.monthIndex === viewMonthIndex &&
                  selected?.day === day;

                return (
                  <View key={`day-${day}`} style={styles.dayCell}>
                    <TouchableOpacity
                      activeOpacity={0.75}
                      disabled={!selectable}
                      onPress={() => handleDayPress(day)}
                      style={[
                        styles.dayCircle,
                        isSelected && styles.dayCircleSelected,
                      ]}
                    >
                      <Text
                        style={[
                          styles.dayText,
                          !selectable && styles.dayTextDisabled,
                          isSelected && styles.dayTextSelected,
                        ]}
                      >
                        {day}
                      </Text>
                    </TouchableOpacity>
                  </View>
                );
              })}
            </View>
          </View>
        ) : null}

        {mode === "months" ? (
          <View style={styles.monthGrid}>
            {MONTH_SHORT_NAMES.map((label, idx) => {
              const disabled =
                viewYear === maxParts.year && idx > maxMonthIndex;
              const active = idx === viewMonthIndex;
              return (
                <TouchableOpacity
                  key={label}
                  activeOpacity={0.8}
                  disabled={disabled}
                  onPress={() => handleSelectMonth(idx)}
                  style={[
                    styles.gridPill,
                    styles.monthCell,
                    active && styles.gridPillActive,
                    disabled && styles.gridPillDisabled,
                  ]}
                >
                  <Text
                    style={[
                      styles.gridPillText,
                      active && styles.gridPillTextActive,
                      disabled && styles.gridPillTextDisabled,
                    ]}
                  >
                    {label}
                  </Text>
                </TouchableOpacity>
              );
            })}
          </View>
        ) : null}

        {mode === "years" ? (
          <ScrollView
            style={styles.yearScroll}
            contentContainerStyle={styles.yearGrid}
            showsVerticalScrollIndicator={false}
          >
            {yearsDesc.map((year) => {
              const active = year === viewYear;
              return (
                <TouchableOpacity
                  key={year}
                  activeOpacity={0.8}
                  onPress={() => handleSelectYear(year)}
                  style={[
                    styles.gridPill,
                    styles.yearCell,
                    active && styles.gridPillActive,
                  ]}
                >
                  <Text
                    style={[
                      styles.gridPillText,
                      active && styles.gridPillTextActive,
                    ]}
                  >
                    {year}
                  </Text>
                </TouchableOpacity>
              );
            })}
          </ScrollView>
        ) : null}

        {/* Footer Actions */}
        <View style={styles.footer}>
          {onClear && (value.trim() || selected) ? (
            <TouchableOpacity
              activeOpacity={0.8}
              onPress={() => {
                hapticLight();
                onClear();
                onClose();
              }}
              style={styles.secondaryBtn}
            >
              <Text style={styles.secondaryBtnText}>Clear</Text>
            </TouchableOpacity>
          ) : (
            <TouchableOpacity
              activeOpacity={0.8}
              onPress={() => {
                hapticLight();
                onClose();
              }}
              style={styles.secondaryBtn}
            >
              <Text style={styles.secondaryBtnText}>Cancel</Text>
            </TouchableOpacity>
          )}

          <View style={styles.confirmWrap}>
            <PrimaryButton
              title={
                selectedPreview ? `Confirm (${selectedPreview})` : "Confirm Date"
              }
              disabled={!selectedPreview}
              onPress={() => {
                if (!selectedPreview) return;
                onSelect(selectedPreview);
                onClose();
              }}
            />
          </View>
        </View>
      </View>
    </SwipeableBottomSheet>
  );
}

const styles = StyleSheet.create({
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingBottom: SPACING.sm,
  },
  headerTextWrap: {
    flex: 1,
    paddingRight: SPACING.sm,
  },
  title: {
    fontSize: 18,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  subtitle: {
    marginTop: 2,
    fontSize: 13,
    fontWeight: "500",
    color: COLORS.textSecondary,
  },
  closeBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  body: {
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.xs,
  },
  navBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.md,
  },
  navArrowBtn: {
    width: 36,
    height: 36,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  navArrowDisabled: {
    opacity: 0.35,
  },
  selectorPills: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
  },
  selectorPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
  },
  selectorPillActive: {
    backgroundColor: COLORS.brandTint,
  },
  selectorPillText: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  selectorPillTextActive: {
    color: COLORS.brandPrimary,
  },
  calendarBox: {
    height: 274,
  },
  weekdayRow: {
    flexDirection: "row",
    marginBottom: 6,
  },
  weekdayCell: {
    width: "14.2857%",
    alignItems: "center",
    paddingVertical: 4,
  },
  weekdayText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.textMutedSpec,
  },
  daysGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
  },
  dayCell: {
    width: "14.2857%",
    height: 40,
    alignItems: "center",
    justifyContent: "center",
  },
  dayCircle: {
    width: 36,
    height: 36,
    borderRadius: RADII.pill,
    alignItems: "center",
    justifyContent: "center",
  },
  dayCircleSelected: {
    backgroundColor: COLORS.brandPrimary,
  },
  dayText: {
    fontSize: 14,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  dayTextDisabled: {
    color: COLORS.textMutedSpec,
    opacity: 0.4,
  },
  dayTextSelected: {
    color: COLORS.white,
    fontWeight: "700",
  },
  monthGrid: {
    height: 274,
    flexDirection: "row",
    flexWrap: "wrap",
    alignContent: "flex-start",
    gap: 8,
    paddingTop: SPACING.sm,
  },
  monthCell: {
    width: "31.5%",
  },
  yearScroll: {
    height: 274,
  },
  yearGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    paddingVertical: SPACING.xs,
  },
  yearCell: {
    width: "23%",
  },
  gridPill: {
    paddingVertical: 12,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  gridPillActive: {
    backgroundColor: COLORS.brandPrimary,
  },
  gridPillDisabled: {
    opacity: 0.35,
  },
  gridPillText: {
    fontSize: 14,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  gridPillTextActive: {
    color: COLORS.white,
    fontWeight: "700",
  },
  gridPillTextDisabled: {
    color: COLORS.textMutedSpec,
  },
  footer: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
    marginTop: SPACING.md,
  },
  secondaryBtn: {
    height: 54,
    paddingHorizontal: SPACING.base,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  secondaryBtnText: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textSecondary,
  },
  confirmWrap: {
    flex: 1,
  },
});
