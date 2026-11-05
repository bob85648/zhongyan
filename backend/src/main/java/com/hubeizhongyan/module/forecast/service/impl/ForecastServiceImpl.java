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

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hubeizhongyan.common.exception.BusinessException;
import com.hubeizhongyan.module.forecast.dto.ForecastImportResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastOptionResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastPointResponse;
import com.hubeizhongyan.module.forecast.dto.RawImportResponse;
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
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestTemplate;
import org.springframework.web.util.UriComponentsBuilder;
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
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final RestTemplate restTemplate = new RestTemplate();

    @Value("${app.ml-service.base-url:http://localhost:8001}")
    private String mlServiceBaseUrl;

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

        insertRows(rows);

        return ForecastImportResponse.builder()
            .importedRows(rows.size())
            .replacedRows(replaced)
            .build();
    }

    @Override
    @Transactional
    public RawImportResponse importRawExcel(MultipartFile file) {
        JsonNode result = callMlService(file);
        JsonNode cleaning = result.path("cleaning");
        JsonNode metrics = result.path("metrics");
        JsonNode forecast = result.path("forecast");

        String processKey = result.path("processKey").asText();
        String batchNo = result.path("batchNo").asText();
        String modelVersion = result.path("modelVersion").asText();

        List<Object[]> rows = new ArrayList<>();
        for (JsonNode point : forecast) {
            rows.add(new Object[] {
                processKey,
                result.path("processName").asText(),
                result.path("metricCode").asText(),
                result.path("metricName").asText(),
                batchNo,
                Timestamp.valueOf(LocalDateTime.parse(
                    point.path("forecastTime").asText(), TIME_FORMATTER)),
                point.path("horizonSeconds").asInt(),
                new BigDecimal(point.path("predictedValue").asText()),
                point.hasNonNull("actualValue")
                    ? new BigDecimal(point.path("actualValue").asText()) : null,
                result.path("algo").asText(),
                modelVersion,
            });
        }
        if (rows.isEmpty()) {
            throw new BusinessException("清洗预测服务未返回预测数据点");
        }
        int horizonSeconds = rows.isEmpty() ? 60 : (int) rows.get(0)[6];
        jdbcTemplate.update(
            "DELETE FROM ads_metric_forecast WHERE process_key = ? AND batch_no = ? "
                + "AND horizon_seconds = ? AND model_version = ?",
            processKey, batchNo, horizonSeconds, modelVersion);
        insertRows(rows);

        return RawImportResponse.builder()
            .processName(result.path("processName").asText())
            .batchNo(batchNo)
            .totalRows(cleaning.path("totalRows").asInt())
            .normalRows(cleaning.path("normalRows").asInt())
            .headRows(cleaning.path("headRows").asInt())
            .tailRows(cleaning.path("tailRows").asInt())
            .outOfRangeRows(cleaning.path("outOfRangeRows").asInt())
            .maePersistence(metrics.path("maePersistence").asDouble())
            .maeModel(metrics.path("maeModel").asDouble())
            .skill(metrics.path("skill").asDouble())
            .importedPoints(rows.size())
            .build();
    }

    @Override
    public JsonNode trainStatus() {
        try {
            String response = restTemplate.getForObject(
                mlServiceBaseUrl + "/train-status", String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException("训练状态查询失败，请确认 Python 服务已启动: " + exc.getMessage());
        }
    }

    @Override
    public JsonNode models() {
        try {
            String response = restTemplate.getForObject(
                mlServiceBaseUrl + "/models", String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException("模型清单查询失败，请确认 Python 服务已启动: " + exc.getMessage());
        }
    }

    @Override
    public JsonNode trainingCapabilities() {
        return getMlJson("/training-capabilities", "训练能力查询失败");
    }

    @Override
    public JsonNode createExperiment(JsonNode payload) {
        return postMlJson("/experiments", payload, "创建算法实验失败");
    }

    @Override
    public JsonNode experiments() {
        return getMlJson("/experiments", "实验记录查询失败");
    }

    @Override
    public JsonNode experiment(String experimentId) {
        return getMlJson("/experiments/" + experimentId, "实验进度查询失败");
    }

    @Override
    public JsonNode cancelExperiment(String experimentId) {
        return postMlJson("/experiments/" + experimentId + "/cancel",
            objectMapper.createObjectNode(), "取消实验失败");
    }

    @Override
    public JsonNode publishExperiment(String experimentId) {
        return postMlJson("/experiments/" + experimentId + "/publish",
            objectMapper.createObjectNode(), "模型验证发布失败");
    }

    @Override
    public byte[] downloadExperimentReport(String experimentId, String format) {
        try {
            String url = UriComponentsBuilder.fromUriString(
                    mlServiceBaseUrl + "/experiments/" + experimentId + "/report")
                .queryParam("format", format).build().encode().toUriString();
            ResponseEntity<byte[]> response = restTemplate.exchange(
                url, HttpMethod.GET, HttpEntity.EMPTY, byte[].class);
            return response.getBody() == null ? new byte[0] : response.getBody();
        } catch (RestClientException exc) {
            throw new BusinessException("实验报告下载失败: " + exc.getMessage());
        }
    }

    @Override
    public JsonNode previewModel(JsonNode payload) {
        return postMlJson("/models/preview", payload, "模型预测试用失败");
    }

    private JsonNode getMlJson(String path, String message) {
        try {
            String response = restTemplate.getForObject(mlServiceBaseUrl + path, String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException(message + ": " + exc.getMessage());
        }
    }

    private JsonNode postMlJson(String path, JsonNode payload, String message) {
        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            String response = restTemplate.postForObject(
                mlServiceBaseUrl + path, new HttpEntity<>(payload.toString(), headers), String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException(message + ": " + exc.getMessage());
        }
    }

    @Override
    public byte[] downloadModel(String processKey, int horizonSeconds, String version) {
        try {
            String url = UriComponentsBuilder.fromUriString(mlServiceBaseUrl + "/models/download")
                .queryParam("processKey", processKey)
                .queryParam("horizonSeconds", horizonSeconds)
                .queryParam("version", version)
                .build()
                .encode()
                .toUriString();
            ResponseEntity<byte[]> response = restTemplate.exchange(
                url, HttpMethod.GET, HttpEntity.EMPTY, byte[].class);
            return response.getBody() == null ? new byte[0] : response.getBody();
        } catch (RestClientException exc) {
            throw new BusinessException("模型下载失败，请确认模型版本存在且 Python 服务已启动: "
                + exc.getMessage());
        }
    }

    @Override
    public JsonNode alertConfig() {
        try {
            String response = restTemplate.getForObject(
                mlServiceBaseUrl + "/alert-config", String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException("预警阈值配置查询失败，请确认 Python 服务已启动: " + exc.getMessage());
        }
    }

    @Override
    public JsonNode predictLatest(JsonNode payload) {
        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            String response = restTemplate.postForObject(
                mlServiceBaseUrl + "/predict-latest",
                new HttpEntity<>(payload.toString(), headers),
                String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException("实时预测调用失败: " + exc.getMessage());
        }
    }

    @Override
    public JsonNode chainWhatIf(String fromKey, double delta) {
        try {
            String response = restTemplate.getForObject(
                mlServiceBaseUrl + "/chain-whatif?fromKey={fromKey}&delta={delta}",
                String.class, fromKey, String.valueOf(delta));
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException("链式推演调用失败: " + exc.getMessage());
        }
    }

    @Override
    public JsonNode chainAnalysis() {
        try {
            String response = restTemplate.getForObject(
                mlServiceBaseUrl + "/chain-analysis", String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException("传递链分析查询失败，请确认 Python 服务已启动: " + exc.getMessage());
        }
    }

    @Override
    public JsonNode train(String processKey) {
        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            String response = restTemplate.postForObject(
                mlServiceBaseUrl + "/train",
                new HttpEntity<>("{\"processKey\":\"" + processKey + "\"}", headers),
                String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException | IOException exc) {
            throw new BusinessException("模型训练失败: " + exc.getMessage());
        }
    }

    /**
     * 调用 Python 清洗预测服务。文件以 multipart 转发，服务同步返回清洗与预测结果。
     */
    private JsonNode callMlService(MultipartFile file) {
        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.MULTIPART_FORM_DATA);
            ByteArrayResource resource = new ByteArrayResource(file.getBytes()) {
                @Override
                public String getFilename() {
                    return file.getOriginalFilename();
                }
            };
            MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
            body.add("file", resource);
            String response = restTemplate.postForObject(
                mlServiceBaseUrl + "/clean-predict",
                new HttpEntity<>(body, headers), String.class);
            return objectMapper.readTree(response);
        } catch (RestClientException exc) {
            throw new BusinessException("清洗预测服务调用失败，请确认 Python 服务已启动: " + exc.getMessage());
        } catch (IOException exc) {
            throw new BusinessException("清洗预测服务响应解析失败: " + exc.getMessage());
        }
    }

    private void insertRows(List<Object[]> rows) {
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
