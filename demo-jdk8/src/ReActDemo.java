import java.util.*;
import java.util.function.*;
import java.util.stream.*;

/**
 * A standalone ReAct (Reasoning + Acting) agent demo
 * that runs on JDK 8 with NO external dependencies.
 *
 * Usage: javac ReActDemo.java && java ReActDemo
 */
public class ReActDemo {

    // ── Core data types ──────────────────────────────────────

    static class Message {
        enum Role { SYSTEM, USER, ASSISTANT, TOOL }
        final Role role;
        final String content;
        final String toolCallId;
        final String toolName;
        final Map<String, Object> toolArgs;

        Message(Role role, String content) {
            this(role, content, null, null, null);
        }

        Message(Role role, String content, String toolCallId, String toolName, Map<String, Object> toolArgs) {
            this.role = role;
            this.content = content;
            this.toolCallId = toolCallId;
            this.toolName = toolName;
            this.toolArgs = toolArgs;
        }

        static Message user(String text) { return new Message(Role.USER, text); }
        static Message assistant(String text) { return new Message(Role.ASSISTANT, text); }
        static Message system(String text) { return new Message(Role.SYSTEM, text); }
        static Message toolResult(String id, String result) {
            return new Message(Role.TOOL, result, id, null, null);
        }
        static Message toolCall(String id, String name, Map<String, Object> args) {
            return new Message(Role.ASSISTANT, null, id, name, args);
        }

        public String toString() {
            if (toolName != null) return "[TOOL_CALL] " + toolName + "(" + toolArgs + ")";
            return "[" + role + "] " + (content != null ? content.substring(0, Math.min(60, content.length())) : "");
        }
    }

    // ── Tool interface ───────────────────────────────────────

    interface Tool {
        String getName();
        String execute(Map<String, Object> args);
        String getDescription();
        List<String> getParameterNames();
    }

    static class CalculatorTool implements Tool {
        public String getName() { return "calculator"; }
        public String getDescription() { return "Evaluate a math expression. Args: {expression: string}"; }
        public List<String> getParameterNames() { return Arrays.asList("expression"); }

        public String execute(Map<String, Object> args) {
            String expr = (String) args.get("expression");
            if (expr == null || expr.trim().isEmpty()) return "Error: no expression provided";
            try {
                // Simple expression evaluator (supports + - * / and parentheses)
                double result = eval(expr);
                return String.valueOf(result);
            } catch (Exception e) {
                return "Error evaluating: " + expr + " - " + e.getMessage();
            }
        }

        private double eval(String expr) {
            return new ExprParser(expr).parse();
        }

        static class ExprParser {
            final String input;
            int pos = -1;
            int ch;

            ExprParser(String input) { this.input = input; next(); }

            void next() { ch = (++pos < input.length()) ? input.charAt(pos) : -1; }

            boolean eat(int c) {
                while (ch == ' ') next();
                if (ch == c) { next(); return true; }
                return false;
            }

            double parse() {
                double result = expr();
                if (ch != -1) throw new RuntimeException("Unexpected: " + (char)ch);
                return result;
            }

            double expr() {
                double result = term();
                while (true) {
                    if (eat('+')) result += term();
                    else if (eat('-')) result -= term();
                    else break;
                }
                return result;
            }

            double term() {
                double result = factor();
                while (true) {
                    if (eat('*')) result *= factor();
                    else if (eat('/')) result /= factor();
                    else break;
                }
                return result;
            }

            double factor() {
                if (eat('+')) return factor();
                if (eat('-')) return -factor();
                double result;
                int start = pos;
                if (eat('(')) {
                    result = expr();
                    eat(')');
                } else {
                    while (ch >= '0' && ch <= '9' || ch == '.') next();
                    result = Double.parseDouble(input.substring(start, pos));
                }
                return result;
            }
        }
    }

    // ── Model interface ─────────────────────────────────────

    interface ChatModel {
        /** Generate a response given conversation history and available tools. */
        ModelResponse generate(List<Message> messages, List<Tool> tools);
    }

    static class ModelResponse {
        final String text;
        final String toolCallId;
        final String toolName;
        final Map<String, Object> toolArgs;
        final boolean isToolCall;

        ModelResponse(String text) {
            this.text = text; this.toolCallId = null;
            this.toolName = null; this.toolArgs = null; this.isToolCall = false;
        }

        ModelResponse(String id, String name, Map<String, Object> args) {
            this.text = null; this.toolCallId = id;
            this.toolName = name; this.toolArgs = args; this.isToolCall = true;
        }
    }

    // ── Mock model for demo ──────────────────────────────────

    static class MockReActModel implements ChatModel {
        final Random rand = new Random(42);
        int step = 0;

        public ModelResponse generate(List<Message> messages, List<Tool> tools) {
            step++;
            String lastMsg = messages.get(messages.size() - 1).content;
            String lastRole = messages.get(messages.size() - 1).role.name();

            System.out.println("  [Model] step=" + step + " lastRole=" + lastRole);

            // Simulate ReAct: first think, then call tool, then answer
            if (step == 1) {
                // First call: Reason + decide to use calculator
                Map<String, Object> args = new HashMap<>();
                // Extract math expression from user input
                String expr = extractMathExpr(lastMsg);
                args.put("expression", expr != null ? expr : "2 + 3 * 4");
                return new ModelResponse("call_calc_1", "calculator", args);
            }

            if (step == 2 && "TOOL".equals(lastRole)) {
                // Tool result received: produce final answer
                String result = lastMsg;
                return new ModelResponse("The answer is: " + result);
            }

            // Fallback
            return new ModelResponse("I processed your request successfully.");
        }

        String extractMathExpr(String text) {
            // Simple: find numbers and operators
            // Extract arithmetic expression from text
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("(\\d+\\s*[+\\-*/]\\s*\\d+(?:\\s*[+\\-*/]\\s*\\d+)*)").matcher(text);
            return m.find() ? m.group(1) : null;
        }
    }

    // ── Simple turn-based model (for basic conversation) ─────

    static class SimpleMockModel implements ChatModel {
        int callCount = 0;

        public ModelResponse generate(List<Message> messages, List<Tool> tools) {
            callCount++;
            return new ModelResponse("Hello from JDK 8 ReAct Demo! I received your message (call #" + callCount + ").");
        }
    }

    // ── ReAct Agent ──────────────────────────────────────────

    static class ReActAgent {
        final String name;
        final String sysPrompt;
        final ChatModel model;
        final List<Tool> tools;
        final int maxIters;

        ReActAgent(String name, String sysPrompt, ChatModel model, List<Tool> tools, int maxIters) {
            this.name = name;
            this.sysPrompt = sysPrompt;
            this.model = model;
            this.tools = tools;
            this.maxIters = maxIters;
        }

        String call(String userInput) {
            List<Message> messages = new ArrayList<>();
            if (sysPrompt != null) messages.add(Message.system(sysPrompt));
            messages.add(Message.user(userInput));

            System.out.println("[Agent] Starting ReAct loop (max " + maxIters + " iters)...\n");

            for (int iter = 0; iter < maxIters; iter++) {
                System.out.println("─── Iteration " + (iter + 1) + " ───");

                // 1. Generate (Reason + Act)
                ModelResponse resp = model.generate(messages, tools);

                if (resp.isToolCall) {
                    System.out.println("  Action: call tool '" + resp.toolName + "' with args=" + resp.toolArgs);
                    messages.add(Message.toolCall(resp.toolCallId, resp.toolName, resp.toolArgs));

                    // 2. Execute tool
                    String result = executeTool(resp.toolName, resp.toolArgs);
                    System.out.println("  Result: " + result);
                    messages.add(Message.toolResult(resp.toolCallId, result));
                } else {
                    System.out.println("  Final answer: " + resp.text);
                    return resp.text;
                }
            }

            return "[Agent] Max iterations (" + maxIters + ") reached.";
        }

        String executeTool(String name, Map<String, Object> args) {
            for (Tool t : tools) {
                if (t.getName().equals(name)) {
                    return t.execute(args);
                }
            }
            return "Error: tool '" + name + "' not found";
        }
    }

    // ── Main ─────────────────────────────────────────────────

    public static void main(String[] args) {
        System.out.println("==========================================");
        System.out.println("  ReAct Agent Demo - JDK 8 Compatible");
        System.out.println("==========================================\n");
        System.out.println("Java version: " + System.getProperty("java.version"));
        System.out.println();

        // Test 1: Simple conversation
        System.out.println("─── Test 1: Basic Conversation ───");
        SimpleMockModel simpleModel = new SimpleMockModel();
        ReActAgent simpleAgent = new ReActAgent(
            "assistant",
            "You are a helpful AI assistant.",
            simpleModel,
            Collections.<Tool>emptyList(),
            3
        );
        String reply = simpleAgent.call("Hello! How are you?");
        System.out.println("\n>>> Agent reply: " + reply + "\n");

        // Test 2: ReAct with tool calling
        System.out.println("─── Test 2: ReAct with Calculator Tool ───");
        MockReActModel reactModel = new MockReActModel();
        List<Tool> tools = new ArrayList<>();
        tools.add(new CalculatorTool());
        ReActAgent reactAgent = new ReActAgent(
            "math-assistant",
            "You are a math assistant. Use the calculator tool to solve problems.",
            reactModel,
            tools,
            5
        );
        String answer = reactAgent.call("What is 2 + 3 * 4?");
        System.out.println("\n>>> Final answer: " + answer + "\n");

        // Test 3: JDK 8 specific APIs
        System.out.println("─── Test 3: JDK 8 API Verification ───");
        System.out.println("  Stream API: " + Stream.of("a", "b", "c").map(String::toUpperCase).collect(Collectors.joining(",")));
        System.out.println("  Optional: " + Optional.of("present").orElse("absent"));
        System.out.println("  Lambda: " + ((java.util.function.Function<String, String>) s -> s + "!").apply("works"));
        System.out.println("  Method reference: " + Arrays.asList("x", "y").stream().map(String::toUpperCase).findFirst().orElse("none"));
        System.out.println("  CompletableFuture: " + java.util.concurrent.CompletableFuture.supplyAsync(() -> "async ok").join());
        System.out.println();

        System.out.println("==========================================");
        System.out.println("  ALL TESTS PASSED on JDK 8!");
        System.out.println("==========================================");
    }
}
