import java.io.*;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Properties;
import java.util.concurrent.TimeUnit;

/**
 * Локальный демон Mirro: держит сервер живым, гоняет цикл авто-обновления
 * knowledge_graph и планировщик задач, логирует всё. Один экземпляр.
 *
 * Запуск: java -cp D:\Mirro\daemon MirroDaemon [путь к daemon.properties]
 */
public class MirroDaemon {
    private static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");
    private final Properties cfg = new Properties();
    private final Path repo;
    private final Path logFile;
    private final Path lockFile;
    private final Path stopFlag;
    private final String python;
    private final int intervalMinutes;
    private final int ramMinMb;
    private final int port;

    public MirroDaemon(Path config) throws IOException {
        try (InputStream in = Files.newInputStream(config)) {
            cfg.load(in);
        }
        repo = Paths.get(cfg.getProperty("repo", "D:/Mirro"));
        python = cfg.getProperty("python", "python");
        intervalMinutes = Integer.parseInt(cfg.getProperty("intervalMinutes", "60"));
        ramMinMb = Integer.parseInt(cfg.getProperty("ramMinMb", "2500"));
        port = Integer.parseInt(cfg.getProperty("serverPort", "3443"));
        logFile = repo.resolve("logs/daemon.log");
        lockFile = repo.resolve("daemon/daemon.lock");
        stopFlag = repo.resolve("daemon/stop.flag");
        Files.createDirectories(logFile.getParent());
    }

    private synchronized void log(String msg) {
        String line = "[" + LocalDateTime.now().format(TS) + "] " + msg;
        System.out.println(line);
        try {
            Files.writeString(logFile, line + System.lineSeparator(),
                    StandardCharsets.UTF_8, StandardOpenOption.CREATE, StandardOpenOption.APPEND);
        } catch (IOException ignored) {
        }
    }

    private boolean portOpen() {
        try (Socket s = new Socket()) {
            s.connect(new InetSocketAddress("127.0.0.1", port), 700);
            return true;
        } catch (IOException e) {
            return false;
        }
    }

    private void ensureServer() {
        if (portOpen()) {
            return;
        }
        log("сервер не отвечает на :" + port + " — запускаю");
        try {
            ProcessBuilder pb = new ProcessBuilder(python, "core/mirro_core.py");
            pb.directory(repo.toFile());
            pb.redirectErrorStream(true);
            pb.redirectOutput(ProcessBuilder.Redirect.appendTo(
                    repo.resolve("logs/mirro_daemon_out.log").toFile()));
            pb.start();
            for (int i = 0; i < 20 && !portOpen(); i++) {
                Thread.sleep(1500);
            }
            log(portOpen() ? "сервер поднялся" : "сервер пока не отвечает");
        } catch (Exception e) {
            log("не удалось запустить сервер: " + e.getMessage());
        }
    }

    private int runPython(String script, String... extraArgs) {
        try {
            java.util.List<String> cmd = new java.util.ArrayList<>();
            cmd.add(python);
            cmd.add(script);
            java.util.Collections.addAll(cmd, extraArgs);
            ProcessBuilder pb = new ProcessBuilder(cmd);
            pb.directory(repo.toFile());
            pb.redirectErrorStream(true);
            Process p = pb.start();
            p.getOutputStream().close();
            String out = new String(p.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
            if (!p.waitFor(20, TimeUnit.MINUTES)) {
                p.destroyForcibly();
                log(script + ": таймаут");
                return 124;
            }
            int code = p.exitValue();
            String tail = out.strip();
            if (tail.length() > 1500) {
                tail = tail.substring(tail.length() - 1500);
            }
            if (!tail.isBlank()) {
                log(script + " -> " + tail);
            }
            return code;
        } catch (Exception e) {
            log(script + ": ошибка " + e.getMessage());
            return 1;
        }
    }

    private void cycle() {
        ensureServer();
        runPython("tools/auto_kg_update.py");
        runPython("tools/dev_planner.py", "--next");
        runPython("tools/dev_executor.py");
        runPython("tools/code_checkup.py", "--tasks", "--if-due", "20");
    }

    public static void main(String[] args) throws Exception {
        Path config = Paths.get(args.length > 0 ? args[0] : "D:/Mirro/daemon/daemon.properties");
        MirroDaemon d = new MirroDaemon(config);
        try (FileChannel ch = FileChannel.open(d.lockFile,
                StandardOpenOption.CREATE, StandardOpenOption.WRITE)) {
            FileLock lock = ch.tryLock();
            if (lock == null) {
                d.log("демон уже запущен — выхожу");
                return;
            }
            Files.deleteIfExists(d.stopFlag);
            Runtime.getRuntime().addShutdownHook(new Thread(() -> d.log("остановка демона")));
            d.log("старт: repo=" + d.repo + ", интервал=" + d.intervalMinutes + " мин");
            int firstDelay = Integer.parseInt(
                    d.cfg.getProperty("firstCycleDelaySeconds", "0"));
            for (int i = 0; i < firstDelay && !Files.exists(d.stopFlag); i++) {
                Thread.sleep(1000);
            }
            while (!Files.exists(d.stopFlag)) {
                try {
                    d.cycle();
                } catch (Exception e) {
                    d.log("цикл упал: " + e);
                }
                for (int i = 0; i < d.intervalMinutes * 60; i++) {
                    if (Files.exists(d.stopFlag)) {
                        break;
                    }
                    Thread.sleep(1000);
                }
            }
            d.log("стоп по флагу " + d.stopFlag);
        }
    }
}
