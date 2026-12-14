import { StyleSheet, View } from "react-native";
import { Tabs } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Gift, Home, Store, User } from "lucide-react-native";
import { COLORS } from "@/theme/tokens";
import { hapticSelection } from "@/utils/haptics";

export default function TabsLayout() {
  const insets = useSafeAreaInsets();

  return (
    <Tabs
      screenListeners={{
        tabPress: () => {
          hapticSelection();
        },
      }}
      screenOptions={{
        headerShown: true,
        headerShadowVisible: false,
        headerStyle: {
          backgroundColor: COLORS.bgPrimary,
        },
        headerTitleStyle: {
          color: COLORS.textPrimary,
          fontWeight: "700",
        },
        tabBarActiveTintColor: COLORS.brandPrimary,
        tabBarInactiveTintColor: COLORS.textSecondary,
        tabBarLabelStyle: {
          fontSize: 11,
          fontWeight: "600",
        },
        tabBarStyle: {
          position: "absolute",
          left: 0,
          right: 0,
          marginHorizontal: 20,
          bottom: Math.max(insets.bottom, 12) + 6,
          height: 64,
          borderRadius: 24,
          borderTopWidth: 0,
          borderWidth: 1,
          borderColor: "rgba(17, 17, 17, 0.06)",
          backgroundColor: "rgba(255, 255, 255, 0.92)",
          elevation: 10,
          shadowColor: COLORS.textPrimary,
          shadowOffset: { width: 0, height: 8 },
          shadowOpacity: 0.08,
          shadowRadius: 16,
          overflow: "hidden",
          paddingBottom: 6,
          paddingTop: 6,
        },
        tabBarBackground: () => (
          <View
            style={[
              StyleSheet.absoluteFill,
              { backgroundColor: "rgba(255, 255, 255, 0.92)" },
            ]}
          />
        ),
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: "Home",
          headerShown: false,
          tabBarIcon: ({ color, size }) => (
            <Home color={color} size={size} strokeWidth={1.75} />
          ),
        }}
      />
      <Tabs.Screen
        name="market"
        options={{
          title: "Buy & Sell",
          headerShown: false,
          tabBarIcon: ({ color, size }) => (
            <Store color={color} size={size} strokeWidth={1.75} />
          ),
        }}
      />
      <Tabs.Screen
        name="giveaway"
        options={{
          title: "Giveaway",
          headerShown: false,
          tabBarIcon: ({ color, size }) => (
            <Gift color={color} size={size} strokeWidth={1.75} />
          ),
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{
          title: "Profile",
          tabBarIcon: ({ color, size }) => (
            <User color={color} size={size} strokeWidth={1.75} />
          ),
        }}
      />
    </Tabs>
  );
}
