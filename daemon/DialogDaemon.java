import java.io.*;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Properties;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Диалоговый демон Mirro: периодически гоняет tools/dialog_probe.py через
 * работающий сервер, логирует найденные баги диалога в logs/dialog_daemon.log.
 * Сервер не запускает и не перезапускает — только тестирует.
 * Один экземпляр (lock daemon/dialog.lock).
 *
 * Запуск: java -cp D:\Mirro\daemon DialogDaemon [путь к dialog.properties]
 */
public class DialogDaemon {
    private static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");
    private final Properties cfg = new Properties();
    private final Path repo;
    private final Path logFile;
    private final Path lockFile;
    private final Path stopFlag;
    private final Path reportFile;
    private final String python;
    private final String probe;
    private final int intervalMinutes;
    private final int port;

    public DialogDaemon(Path config) throws IOException {
        try (InputStream in = Files.newInputStream(config)) {
            cfg.load(in);
        }
        repo = Paths.get(cfg.getProperty("repo", "D:/Mirro"));
        python = cfg.getProperty("python", "python");
        probe = cfg.getProperty("probe", "tools/dialog_probe.py");
        intervalMinutes = Integer.parseInt(cfg.getProperty("intervalMinutes", "45"));
        port = Integer.parseInt(cfg.getProperty("serverPort", "3443"));
        logFile = repo.resolve("logs/dialog_daemon.log");
        lockFile = repo.resolve("daemon/dialog.lock");
        stopFlag = repo.resolve("daemon/dialog.stop.flag");
        reportFile = repo.resolve("tools/dialog_report.json");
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

    /** Разбор отчёта зонда: total/ok/failed и id проваленных кейсов. */
    private String summarizeReport() {
        try {
            if (!Files.exists(reportFile)) {
                return "отчёт не найден";
            }
            String txt = Files.readString(reportFile, StandardCharsets.UTF_8);
            int total = num(txt, "total");
            int ok = num(txt, "ok");
            int failed = num(txt, "failed");
            List<String> ids = new ArrayList<>();
            int idx = txt.indexOf("\"failures\":");
            if (idx >= 0) {
                int end = txt.indexOf("\"results\":", idx);
                String block = end > idx ? txt.substring(idx, end) : txt.substring(idx);
                Matcher m = Pattern.compile("\"id\":\\s*\"([^\"]+)\"").matcher(block);
                while (m.find() && ids.size() < 30) {
                    ids.add(m.group(1));
                }
            }
            return "total=" + total + " ok=" + ok + " failed=" + failed +
                    (ids.isEmpty() ? "" : " баги: " + String.join(", ", ids));
        } catch (Exception e) {
            return "ошибка разбора отчёта: " + e.getMessage();
        }
    }

    private static int num(String txt, String key) {
        Matcher m = Pattern.compile("\"" + key + "\":\\s*(\\d+)").matcher(txt);
        return m.find() ? Integer.parseInt(m.group(1)) : -1;
    }

    private void cycle() {
        if (!portOpen()) {
            log("сервер на :" + port + " недоступен — цикл пропущен");
            return;
        }
        try {
            ProcessBuilder pb = new ProcessBuilder(python, probe,
                    "--json", "tools/dialog_report.json");
            pb.directory(repo.toFile());
            pb.redirectErrorStream(true);
            Process p = pb.start();
            p.getOutputStream().close();
            String out = new String(p.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
            if (!p.waitFor(30, TimeUnit.MINUTES)) {
                p.destroyForcibly();
                log("dialog_probe: таймаут");
                return;
            }
            String tail = out.strip();
            if (tail.length() > 800) {
                tail = tail.substring(tail.length() - 800);
            }
            log("dialog_probe exit=" + p.exitValue() + " -> " + tail.replace("\n", " | "));
            log("итог: " + summarizeReport());
        } catch (Exception e) {
            log("dialog_probe: ошибка " + e.getMessage());
        }
    }

    public static void main(String[] args) throws Exception {
        Path config = Paths.get(args.length > 0 ? args[0] : "D:/Mirro/daemon/dialog.properties");
        DialogDaemon d = new DialogDaemon(config);
        try (FileChannel ch = FileChannel.open(d.lockFile,
                StandardOpenOption.CREATE, StandardOpenOption.WRITE)) {
            FileLock lock = ch.tryLock();
            if (lock == null) {
                d.log("диалоговый демон уже запущен — выхожу");
                return;
            }
            Files.deleteIfExists(d.stopFlag);
            Runtime.getRuntime().addShutdownHook(new Thread(() -> d.log("остановка диалогового демона")));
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
