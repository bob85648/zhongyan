/*
 * 文件名称：ForecastServiceImpl
 * 文件说明：预测结果服务实现，基于 JdbcTemplate 操作 ads_metric_forecast 表。
 * 导入采用同序列覆盖策略：以（工序、批次、时域、模型版本）为序列键，先删除旧行
 * 再批量写入，保证同一序列重复导入不产生重复数据。
 * 主要职责：
 * 1. 查询可展示序列筛选项与序列数据点。
 * 2. 解析 Python 侧导出的预测结果 CSV 并批量入库。
 * 3. 对 CSV 结构与数值格式做基础校验，异常行直接报错终止导入。
 * 开发者：czd
 */
package com.hubeizhongyan.module.forecast.service.impl;

import com.hubeizhongyan.common.exception.BusinessException;
import com.hubeizhongyan.module.forecast.dto.ForecastImportResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastOptionResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastPointResponse;
import com.hubeizhongyan.module.forecast.service.ForecastService;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;

@Service
@RequiredArgsConstructor
public class ForecastServiceImpl implements ForecastService {

    private static final DateTimeFormatter TIME_FORMATTER =
        DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");
    private static final List<String> EXPECTED_HEADER = List.of(
        "process_key", "process_name", "metric_code", "metric_name", "batch_no",
        "forecast_time", "horizon_seconds", "predicted_value", "actual_value",
        "algo", "model_version");

    private final JdbcTemplate jdbcTemplate;

    @Override
    public List<ForecastOptionResponse> listOptions() {
        String sql = """
            SELECT process_key, process_name, metric_name, batch_no,
                   horizon_seconds, algo, model_version, COUNT(*) AS point_count
            FROM ads_metric_forecast
            GROUP BY process_key, process_name, metric_name, batch_no,
                     horizon_seconds, algo, model_version
            ORDER BY process_key, batch_no, horizon_seconds
            """;
        return jdbcTemplate.query(sql, (rs, rowNum) -> ForecastOptionResponse.builder()
            .processKey(rs.getString("process_key"))
            .processName(rs.getString("process_name"))
            .metricName(rs.getString("metric_name"))
            .batchNo(rs.getString("batch_no"))
            .horizonSeconds(rs.getInt("horizon_seconds"))
            .algo(rs.getString("algo"))
            .modelVersion(rs.getString("model_version"))
            .pointCount(rs.getInt("point_count"))
            .build());
    }

    @Override
    public List<ForecastPointResponse> listPoints(
        String processKey, String batchNo, int horizonSeconds) {
        String sql = """
            SELECT forecast_time, predicted_value, actual_value
            FROM ads_metric_forecast
            WHERE process_key = ? AND batch_no = ? AND horizon_seconds = ?
            ORDER BY forecast_time
            """;
        return jdbcTemplate.query(sql, (rs, rowNum) -> ForecastPointResponse.builder()
                .forecastTime(rs.getTimestamp("forecast_time").toLocalDateTime()
                    .format(TIME_FORMATTER))
                .predictedValue(rs.getBigDecimal("predicted_value"))
                .actualValue(rs.getBigDecimal("actual_value"))
                .build(),
            processKey, batchNo, horizonSeconds);
    }

    @Override
    @Transactional
    public ForecastImportResponse importCsv(MultipartFile file) {
        List<Object[]> rows = parseCsv(file);
        if (rows.isEmpty()) {
            throw new BusinessException("预测结果文件不包含数据行");
        }

        // 序列键去重后逐一覆盖删除
        Set<String> seriesKeys = new LinkedHashSet<>();
        int replaced = 0;
        for (Object[] row : rows) {
            String key = row[0] + "|" + row[4] + "|" + row[6] + "|" + row[10];
            if (seriesKeys.add(key)) {
                replaced += jdbcTemplate.update(
                    "DELETE FROM ads_metric_forecast "
                        + "WHERE process_key = ? AND batch_no = ? "
                        + "AND horizon_seconds = ? AND model_version = ?",
                    row[0], row[4], row[6], row[10]);
            }
        }

        Long maxId = jdbcTemplate.queryForObject(
            "SELECT COALESCE(MAX(id), 0) FROM ads_metric_forecast", Long.class);
        long nextId = (maxId == null ? 0L : maxId) + 1;

        List<Object[]> inserts = new ArrayList<>(rows.size());
        for (Object[] row : rows) {
            Object[] insert = new Object[row.length + 1];
            insert[0] = nextId++;
            System.arraycopy(row, 0, insert, 1, row.length);
            inserts.add(insert);
        }
        jdbcTemplate.batchUpdate(
            "INSERT INTO ads_metric_forecast (id, process_key, process_name, metric_code, "
                + "metric_name, batch_no, forecast_time, horizon_seconds, predicted_value, "
                + "actual_value, algo, model_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            inserts);

        return ForecastImportResponse.builder()
            .importedRows(rows.size())
            .replacedRows(replaced)
            .build();
    }

    /**
     * 解析预测结果 CSV。字段值本身不含逗号（测点名为中文、数值为纯数字），
     * 因此按逗号直接切分；表头必须与约定列完全一致。
     */
    private List<Object[]> parseCsv(MultipartFile file) {
        List<Object[]> rows = new ArrayList<>();
        try (BufferedReader reader = new BufferedReader(
            new InputStreamReader(file.getInputStream(), StandardCharsets.UTF_8))) {
            String header = reader.readLine();
            if (header == null
                || !EXPECTED_HEADER.equals(Arrays.asList(header.strip().split(",", -1)))) {
                throw new BusinessException("预测结果文件表头不符合约定格式");
            }
            String line;
            int lineNo = 1;
            while ((line = reader.readLine()) != null) {
                lineNo++;
                if (line.isBlank()) {
                    continue;
                }
                String[] parts = line.strip().split(",", -1);
                if (parts.length != EXPECTED_HEADER.size()) {
                    throw new BusinessException("预测结果文件第 " + lineNo + " 行列数不正确");
                }
                try {
                    rows.add(new Object[] {
                        parts[0], parts[1], parts[2], parts[3], parts[4],
                        Timestamp.valueOf(LocalDateTime.parse(parts[5], TIME_FORMATTER)),
                        Integer.parseInt(parts[6]),
                        new BigDecimal(parts[7]),
                        parts[8].isBlank() ? null : new BigDecimal(parts[8]),
                        parts[9], parts[10],
                    });
                } catch (RuntimeException exc) {
                    throw new BusinessException(
                        "预测结果文件第 " + lineNo + " 行数据格式错误: " + exc.getMessage());
                }
            }
        } catch (IOException exc) {
            throw new BusinessException("预测结果文件读取失败: " + exc.getMessage());
        }
        return rows;
    }
}
