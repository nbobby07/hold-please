// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module tt_um_nbobby07_hold_please (
    input wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input wire ena, clk, rst_n
);
    // Bundled-data handshake. Host holds command and payload through ACK.
    reg [7:0] meta, host, pin_meta, pins;
    reg ack, busy, fault, marker, high_page;
    reg [15:0] staging, stretch, pause, watchdog;
    reg [15:0] code [0:63];
    reg [6:0] length, pc;
    reg [7:0] data, drive, drain, tx, rx, count;

    wire request = host[7] != ack;
    wire [2:0] cmd = host[6:4];
    wire [15:0] ins = code[pc[5:0]];
    wire [2:0] pin_id = ins[10:8];
    wire stopping = request && cmd == 5;
    assign uo_out = {ack, busy, fault, marker, high_page ? rx[7:4] : rx[3:0]};
    assign uio_out = data & ~drain;
    assign uio_oe = drive & ~(data & drain) & {8{rst_n && ena && busy}};

    always @(posedge clk) begin
        if (!rst_n || !ena) begin
            meta <= 0;
            host <= 0;
            pin_meta <= 0;
            pins <= 0;
            ack <= 0;
            busy <= 0;
            fault <= 0;
            marker <= 0;
            high_page <= 0;
            staging <= 0;
            stretch <= 0;
            pause <= 0;
            watchdog <= 0;
            length <= 0;
            pc <= 0;
            data <= 0;
            drive <= 0;
            drain <= 0;
            tx <= 0;
            rx <= 0;
            count <= 0;
        end else begin
            meta <= ui_in;
            host <= meta;
            pin_meta <= uio_in;
            pins <= pin_meta;
            if (request) begin
                ack <= host[7];
                if (cmd == 6) high_page <= host[0];
                if (cmd == 5) busy <= 0;
                if (!busy) begin
                    case (cmd)
                        0: staging <= {staging[11:0], host[3:0]};
                        1: if (length < 64) begin
                            code[length[5:0]] <= staging;
                            length <= length + 1'b1;
                        end else fault <= 1;
                        2: begin
                            length <= 0;
                            fault <= 0;
                        end
                        3: stretch <= staging;
                        4: begin
                            busy <= length != 0;
                            fault <= length == 0;
                            pc <= 0;
                            pause <= 0;
                            watchdog <= 0;
                            marker <= 0;
                            data <= 0;
                            drive <= 0;
                            count <= 0;
                            tx <= staging[7:0];
                            rx <= 0;
                        end
                        7: drain <= staging[7:0];
                        default: ;
                    endcase
                end
            end

            if (busy && !stopping) begin
                if (pause != 0) pause <= pause - 1'b1;
                else if (pc >= length) begin
                    busy <= 0;
                    fault <= 1;
                end else begin
                    pc <= pc + 1'b1;
                    watchdog <= 0;
                    case (ins[15:12])
                        0: busy <= 0;
                        1: begin
                            drive[pin_id] <= 1;
                            data[pin_id] <= ins[0];
                        end
                        2: drive[pin_id] <= 0;
                        3: if (pins[pin_id] != ins[0]) begin
                            pc <= pc;
                            watchdog <= watchdog + 1'b1;
                            if (&watchdog) begin
                                busy <= 0;
                                fault <= 1;
                            end
                        end
                        4: pause <= {4'b0, ins[11:0]};
                        5: pause <= stretch;
                        6: begin
                            drive[pin_id] <= 1;
                            data[pin_id] <= ins[0] ? tx[0] : tx[7];
                            tx <= ins[0] ? tx >> 1 : tx << 1;
                        end
                        7: rx <= ins[0] ? {pins[pin_id], rx[7:1]} :
                                         {rx[6:0], pins[pin_id]};
                        8: tx <= ins[7:0];
                        9: count <= ins[7:0];
                        10: begin
                            count <= count - 1'b1;
                            if (count != 1) pc <= {1'b0, ins[5:0]};
                        end
                        11: if (tx != rx) pc <= {1'b0, ins[5:0]};
                        12: pc <= {1'b0, ins[5:0]};
                        13: marker <= ins[0];
                        default: begin
                            fault <= 1;
                            busy <= 0;
                        end
                    endcase
                end
            end
        end
    end

`ifdef FORMAL
    always @* begin
        assert ((uio_oe & uio_out & drain) == 0);
        if (!rst_n || !ena || !busy) assert (uio_oe == 0);
    end
    always @(posedge clk)
        if (!$initstate && !$past(rst_n && ena)) begin
            assert (!busy && !fault && length == 0);
            assert (uio_oe == 0);
        end
`endif
endmodule
`default_nettype wire
